from tests.conftest import login


def test_entrance_workspace_and_board_share_a_local_mark(client):
    mark_url = "/static/shms-mark.svg"
    mark = client.get(mark_url)
    assert mark.status_code == 200
    assert mark.headers["content-type"].startswith("image/svg+xml")
    entrance = client.get("/login")
    login(client, 8)
    for page in (entrance, client.get("/process"), client.get("/board")):
        assert page.status_code == 200
        assert f'rel="icon" type="image/svg+xml" href="{mark_url}"' in page.text
        assert f'class="shms-mark" src="{mark_url}" alt=""' in page.text
