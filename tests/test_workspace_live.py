from tests.conftest import login


def test_live_controls_only_appear_on_home_with_a_rolling_period(client):
    login(client, 1)
    live_script = 'src="/static/workspace-live.js"'
    for path in ("/", "/?area=DIG&period=week"):
        html = client.get(path).text
        assert live_script in html and "<time datetime=" in html
    for path in ("/dashboard", "/?period=custom&start=2026-01-01&end=2026-01-31", "/work"):
        assert live_script not in client.get(path).text
