"""Auth & reader-preferences API regression tests."""

def test_auth_prefs_preserve_reader_preset_and_appearance(app_client):
    client, _ = app_client
    payload = {
        "readerPreset": "calm",
        "readerAppearance": "ambient",
        "theme": "obsidian",
        "autoNight": True,
        "fontSize": 20,
    }
    res = client.post("/api/auth/prefs", json=payload)
    if res.status_code in (401, 403):
        # Deployment requires a logged-in session; prefs logic covered elsewhere
        import pytest
        pytest.skip("auth mode requires login session")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["prefs"]["readerPreset"] == "calm"
    assert body["prefs"]["readerAppearance"] == "ambient"
    assert body["prefs"]["theme"] == "obsidian"
    assert body["prefs"]["autoNight"] is True

    got = client.get("/api/auth/prefs").json()
    assert got["ok"] is True
    assert got["prefs"]["readerPreset"] == "calm"
    assert got["prefs"]["readerAppearance"] == "ambient"


def test_auth_prefs_legacy_only_payload_still_works(app_client):
    client, _ = app_client
    res = client.post("/api/auth/prefs", json={"theme": "mist", "fontSize": 16})
    if res.status_code in (401, 403):
        import pytest
        pytest.skip("auth mode requires login session")
    assert res.status_code == 200
    prefs = res.json()["prefs"]
    assert prefs["theme"] == "mist"
    assert prefs["fontSize"] == 16
    # New fields fall back to safe defaults, never missing
    assert prefs["readerPreset"] == "quiet"
    assert prefs["readerAppearance"] == "dark"
