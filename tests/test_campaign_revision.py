import pytest


@pytest.mark.asyncio
async def test_campaign_currency_platforms_and_stale_history(client):
    async def sign_in(email):
        credentials = {"email": email, "password": "CampaignTest123!"}
        assert (await client.post("/auth/register", json=credentials)).status_code == 201
        assert (await client.post("/auth/login", json=credentials)).status_code == 200
        return {"X-CSRF-Token": client.cookies.get("csrf_token", "")}

    headers = await sign_in("campaign-revision@example.com")
    base = {"niche": "Travel", "audience": "Families", "budget": 50000, "target_reach": 80000}
    assert (await client.post("/campaigns", headers=headers, json=base)).status_code == 422
    draft = {**base, "currency": "INR", "platform_mode": "required", "platforms": ["youtube"]}
    assert (await client.post("/campaigns", headers=headers, json={**draft, "currency": "ZZZ"})).status_code == 422
    made = await client.post("/campaigns", headers=headers, json=draft)
    assert made.status_code == 201
    path = f"/campaigns/{made.json()['id']}"
    assert (await client.get(path)).json()["currency"] == "INR"
    ran = await client.post("/match", headers=headers, json={"campaign_id": made.json()["id"]})
    assert ran.status_code == 200
    assert (await client.put(path, headers=headers, json=draft)).status_code == 422
    changed = await client.put(path, headers=headers, json={**draft, "budget": 60000, "confirmed": True})
    assert changed.status_code == 200
    assert changed.json()["id"] == made.json()["id"]
    assert (await client.get(path)).json()["budget"] == 60000
    analytics = (await client.get(path + "/analytics")).json()
    assert analytics["stale"] is True and analytics["latest_match_run_id"] is None
    assert analytics["match_runs"][0]["id"] == ran.json()["match_run_id"]
    await client.post("/auth/logout", headers=headers)
    other = await sign_in("other-revision@example.com")
    assert (await client.get(path)).status_code == 404
    assert (await client.put(path, headers=other, json={**draft, "confirmed": True})).status_code == 404
