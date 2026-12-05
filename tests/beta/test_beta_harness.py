"""The harness itself, on the UI there is today: it passes now, so a broken harness can't hide behind the xfails."""
from beta_harness import FAILED_RUN, JOB_PROMPT, SIGN_IN_PROMPT, WAITING_FOLDER, configured, seed_downloads, wait_until

HEADERS = {"X-Unshackle": "1"}


def test_the_app_runs_offline_against_the_fakes(downstream, tmp_path, page):
    seed_downloads(tmp_path)
    server = downstream(configured(tmp_path))
    server.log_in(page)
    state = page.request.get(f"{server.url}/api/state").json()
    assert {s["title"] for s in state["series"]} >= {"Harbor Lights", "The Long Field"}  # from the fake Sonarr

    assert FAILED_RUN in {run["id"] for run in page.request.get(f"{server.url}/api/runs").json()}
    assert WAITING_FOLDER in {item["folder"] for item in page.request.get(f"{server.url}/api/leftovers").json()["items"]}

    # a download reaches the fake Unshackle, asks its question, takes the answer and stops
    r = page.request.post(f"{server.url}/api/download", data={"episodeIds": [1003]}, headers=HEADERS)
    assert r.ok, r.text()
    asking = lambda: [run for run in page.request.get(f"{server.url}/api/runs").json()
                      if (run.get("prompt") or {}).get("text") == JOB_PROMPT]
    wait_until(asking, 15)
    run = asking()[0]
    assert page.request.post(f"{server.url}/api/runs/{run['id']}/input", data={"response": "123456"}, headers=HEADERS).ok
    wait_until(lambda: "123456" in server.unshackle.answers)
    assert page.request.post(f"{server.url}/api/runs/{run['id']}/stop", headers=HEADERS).ok
    wait_until(lambda: all(job["status"] == "cancelled" for job in server.unshackle.jobs.values()), 15)

    # a sign-in waits on its question, takes the answer, and is cancelled
    sign_in = f"{server.url}/api/unshackle/authentication/ATVP"  # a service with a series set up
    assert page.request.post(sign_in, data={}, headers=HEADERS).ok
    wait_until(lambda: [s for s in server.unshackle.sessions.values() if s.get("prompt") == SIGN_IN_PROMPT])
    r = page.request.post(f"{sign_in}/input", data={"response": "654321"}, headers=HEADERS)
    assert r.ok, r.text()
    assert "654321" in server.unshackle.answers
    assert page.request.delete(sign_in, data={}, headers=HEADERS).ok
    wait_until(lambda: not server.unshackle.sessions)

    assert page.goto(server.url).ok  # the page itself, in a real browser
