"""Compare pgvector exact and HNSW in an isolated Docker container."""
import argparse
import json
import subprocess
import time
import uuid
from pathlib import Path

import numpy as np

IMAGE = "pgvector/pgvector@sha256:33198da2828a14c30348d2ccb4750833d5ed9a44c88d840a0e523d7417120337"


def main(output, context):
    name = "mi-v2-vector-" + uuid.uuid4().hex[:12]
    docker = ["docker", "--context", context]

    def run(*args, payload=None):
        return subprocess.run([*docker, *args], input=payload, text=True, capture_output=True, check=True).stdout.strip()

    def psql(sql, db="postgres"):
        return run("exec", "-i", name, "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", db, "-At", payload=sql)

    def memory():
        return run("stats", "--no-stream", "--format", "{{.MemUsage}}", name).split(" / ")[0]

    def vectors(rng, n):
        a = rng.normal(size=(n, 384)).astype("float32")
        return a / np.linalg.norm(a, axis=1, keepdims=True)

    start = time.perf_counter()
    run("run", "--rm", "-d", "--name", name, "--network", "none", "--cpus", "1", "--memory", "512m",
        "-e", "POSTGRES_HOST_AUTH_METHOD=trust", IMAGE)
    try:
        for _ in range(50):
            try:
                ready = run("exec", name, "pg_isready", "-U", "postgres", "-h", "127.0.0.1")
                if "accepting connections" in ready:
                    break
            except subprocess.CalledProcessError:
                time.sleep(.25)
        else:
            raise RuntimeError("Disposable pgvector database did not become ready")
        cold = (time.perf_counter() - start) * 1000
        idle = memory()
        psql("CREATE EXTENSION vector;")
        version = psql("SELECT version(); SELECT extversion FROM pg_extension WHERE extname='vector';").splitlines()
        report = []
        rng = np.random.default_rng(60011)
        for n in (500, 5000):
            rows, queries = vectors(rng, n), vectors(rng, 30)
            psql("DROP TABLE IF EXISTS synthetic_vectors; CREATE TABLE synthetic_vectors (id integer PRIMARY KEY, embedding vector(384));")
            start = time.perf_counter()
            psql("COPY synthetic_vectors FROM STDIN;\n" + "\n".join(
                f"{i}\t{row.tolist()}" for i, row in enumerate(rows)
            ) + "\n\\.\nANALYZE synthetic_vectors;")
            load_ms = (time.perf_counter() - start) * 1000

            def query(enabled):
                toggles = "SET enable_seqscan=off;" if enabled else "SET enable_indexscan=off; SET enable_bitmapscan=off;"
                statements = [toggles, "SET hnsw.ef_search=80;",
                              "CREATE TEMP TABLE measured (elapsed float8, ids integer[]);",
                              "DO $$ DECLARE v vector; t timestamptz; r integer[]; BEGIN"]
                for q in queries:
                    statements.extend([
                        f"v := '{q.tolist()}'::vector; t := clock_timestamp();",
                        "SELECT array_agg(id) INTO r FROM (SELECT id FROM synthetic_vectors ORDER BY embedding <=> v LIMIT 10) nearest;",
                        "INSERT INTO measured VALUES (extract(epoch FROM clock_timestamp()-t)*1000, r);",
                    ])
                statements.extend(["END $$;", "SELECT row_to_json(measured) FROM measured;"])
                return [json.loads(line) for line in psql("\n".join(statements)).splitlines() if line.startswith("{")]

            exact = query(False)
            relation_bytes = int(psql("SELECT pg_total_relation_size('synthetic_vectors');"))
            start = time.perf_counter()
            psql("CREATE INDEX synthetic_hnsw ON synthetic_vectors USING hnsw (embedding vector_cosine_ops);")
            index_ms = (time.perf_counter() - start) * 1000
            plan = psql(f"SET enable_seqscan=off; EXPLAIN (FORMAT JSON) SELECT id FROM synthetic_vectors ORDER BY embedding <=> '{queries[0].tolist()}'::vector LIMIT 10;")
            assert "synthetic_hnsw" in plan
            approx = query(True)
            expected = [np.argsort(-(rows @ q), kind="stable")[:10].tolist() for q in queries]
            assert len(exact) == len(approx) == len(expected) == 30
            assert all(set(item["ids"]) == set(target) for item, target in zip(exact, expected))
            report.append(dict(rows=n, import_client_ms=round(load_ms, 2), hnsw_build_client_ms=round(index_ms, 2),
                               postgres_exact_p95_ms=round(float(np.percentile([r["elapsed"] for r in exact], 95)), 3),
                               postgres_hnsw_p95_ms=round(float(np.percentile([r["elapsed"] for r in approx], 95)), 3),
                               postgres_hnsw_recall10=round(float(np.mean([len(set(a["ids"]) & set(b["ids"]))/10
                                                                           for a, b in zip(exact, approx)])), 3),
                               exact_table_bytes=relation_bytes, hnsw_bytes=int(psql("SELECT pg_relation_size('synthetic_hnsw');")),
                               memory_snapshot=memory()))
        psql("CREATE DATABASE restored;")
        run("exec", name, "sh", "-ec",
            "pg_dump -U postgres --format=custom -f /tmp/vector-research.dump postgres && pg_restore -U postgres -d restored /tmp/vector-research.dump")
        assert psql("SELECT count(*) FROM synthetic_vectors;", "restored") == "5000"
        assert psql("SELECT count(*) FROM pg_indexes WHERE indexname='synthetic_hnsw';", "restored") == "1"
        assert psql("SELECT md5(string_agg(embedding::text,',' ORDER BY id)) FROM synthetic_vectors;", "restored") == psql(
            "SELECT md5(string_agg(embedding::text,',' ORDER BY id)) FROM synthetic_vectors;"
        )
        evidence = dict(image=IMAGE, version=version, container_cold_start_ms=round(cold, 2),
                        limits={"cpu": 1, "memory_mib": 512}, idle_docker_memory=idle, runs=report,
                        backup_restore="custom dump restored with all 5000 vectors and HNSW index")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(evidence))
    finally:
        run("stop", name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--context", default="desktop-linux")
    args = parser.parse_args()
    main(args.output, args.context)
