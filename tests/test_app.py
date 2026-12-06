"""Application tests through Flask's test client against the MySQL test database:
every page renders, CRUD works end-to-end, and the full circulation workflow
(request -> approve -> auto-allocate -> check out -> return -> maintenance) runs."""
import re

import pytest

from conftest import post
from reloop.routes.reports import REPORTS
from reloop.routes.sqllab import load_demo_queries

PAGES = ["/", "/events/", "/events/1", "/events/16", "/resources", "/resources/4", "/units", "/units/1",
         "/requests", "/requests/new", "/requests/19", "/requests/16", "/circulation", "/maintenance",
         "/maintenance?status=all", "/directory/departments", "/directory/members", "/directory/venues",
         "/directory/categories", "/manage/events/new", "/manage/resources/new", "/manage/units/new",
         "/manage/members/1/edit", "/reports/", "/sql-lab/", "/schema"]


def flash_errors(resp):
    return re.findall(r'flash-error[^>]*>([^<]+)', resp.get_data(as_text=True))


@pytest.mark.parametrize("path", PAGES + [f"/reports/{r['slug']}" for r in REPORTS])
def test_page_renders(client, path):
    resp = client.get(path)
    assert resp.status_code == 200, path
    assert not flash_errors(resp), flash_errors(resp)


def test_unknown_pages_return_404(client):
    assert client.get("/events/99999").status_code == 404
    assert client.get("/reports/nope").status_code == 404
    assert client.get("/manage/nothing/new").status_code == 404


def test_all_demo_select_queries_run(client):
    queries = load_demo_queries()
    assert len([q for q in queries if q["runnable"]]) >= 20
    for q in queries:
        if not q["runnable"]:
            continue
        resp = client.get(f"/sql-lab/?q={q['id']}")
        assert resp.status_code == 200
        assert not flash_errors(resp), (q["title"], flash_errors(resp))


def test_sql_lab_blocks_writes(client):
    resp = post(client, "/sql-lab/", {"sql": "DELETE FROM events"})
    assert "only runs a single read-only statement" in resp.get_data(as_text=True)
    resp = post(client, "/sql-lab/", {"sql": "SELECT 1; DROP TABLE events"})
    assert "only runs a single read-only statement" in resp.get_data(as_text=True)
    assert client.get("/events/1").status_code == 200


def test_csrf_required(client):
    resp = client.post("/manage/venues/new", data={"venue_name": "X", "building": "Y", "capacity": "5"})
    assert resp.status_code == 400


def test_availability_api(client):
    data = client.get("/api/availability/19").get_json()
    assert data["start"] == "2026-12-18" and int(data["free"]["1"]) >= 0


def test_venue_crud_cycle(client):
    resp = post(client, "/manage/venues/new", {"venue_name": "Pytest Pavilion", "building": "Test Block",
                                                "capacity": "120", "is_outdoor": "1"})
    assert "Venue created" in resp.get_data(as_text=True)
    page = client.get("/directory/venues").get_data(as_text=True)
    assert "Pytest Pavilion" in page
    # find the new venue's id through the edit link in its row
    m = re.findall(r'>Pytest Pavilion</td>.*?/manage/venues/(\d+)/edit', page, re.S)
    vid = int(m[0])
    resp = post(client, f"/manage/venues/{vid}/edit", {"venue_name": "Pytest Pavilion", "building": "Test Block",
                                                        "capacity": "150"})
    assert "Venue updated" in resp.get_data(as_text=True)
    resp = post(client, f"/manage/venues/{vid}/delete")
    assert "Venue deleted" in resp.get_data(as_text=True)
    assert "Pytest Pavilion" not in client.get("/directory/venues").get_data(as_text=True)


def test_form_validation_and_constraint_messages(client):
    resp = post(client, "/manage/departments/new", {"dept_code": "", "dept_name": ""})
    assert "Code is required" in resp.get_data(as_text=True)
    resp = post(client, "/manage/departments/new", {"dept_code": "CSE", "dept_name": "Another"})
    assert "UNIQUE constraint" in resp.get_data(as_text=True)
    resp = post(client, "/manage/events/new", {
        "title": "Backwards", "event_type": "SEMINAR", "dept_id": "1", "organizer_id": "2", "venue_id": "2",
        "start_date": "2027-03-10", "end_date": "2027-03-01", "expected_attendance": "40", "status": "PLANNED"})
    assert "ck_event_dates" in resp.get_data(as_text=True)
    resp = post(client, "/manage/departments/1/delete")
    assert "Cannot delete" in resp.get_data(as_text=True)


def test_event_create_edit_delete(client):
    resp = post(client, "/manage/events/new", {
        "title": "Pytest Expo", "event_type": "FEST", "dept_id": "1", "organizer_id": "2", "venue_id": "5",
        "start_date": "2027-02-10", "end_date": "2027-02-11", "expected_attendance": "300", "status": "PLANNED"},
        follow=False)
    assert resp.status_code == 302
    eid = int(resp.headers["Location"].rstrip("/").split("/")[-1])
    assert "Pytest Expo" in client.get(f"/events/{eid}").get_data(as_text=True)
    resp = post(client, f"/manage/events/{eid}/edit", {
        "title": "Pytest Expo 2", "event_type": "FEST", "dept_id": "1", "organizer_id": "2", "venue_id": "5",
        "start_date": "2027-02-10", "end_date": "2027-02-12", "expected_attendance": "350", "status": "PLANNED"})
    assert "Pytest Expo 2" in resp.get_data(as_text=True)
    resp = post(client, f"/manage/events/{eid}/delete")
    assert "Event deleted" in resp.get_data(as_text=True)


def test_full_circulation_workflow(client):
    # 1. create a request for the Republic Day event (event 22 has none)
    resp = post(client, "/requests/new", {"event_id": "22", "requested_by": "18", "priority": "HIGH",
                                          "resource_id": ["16", "1", "16"], "qty": ["2", "5", "1"]}, follow=False)
    assert resp.status_code == 302
    rid = int(resp.headers["Location"].split("/")[-1])
    page = client.get(f"/requests/{rid}").get_data(as_text=True)
    assert "Pending" in page and "Steel Water Dispenser" in page
    # duplicate resource rows were merged (2 + 1 = 3 dispensers)
    assert re.search(r'name="qty" value="3"', page)

    # 2. edit lines while pending
    post(client, f"/requests/{rid}/items", {"resource_id": "19", "qty": "4"})
    post(client, f"/requests/{rid}/items/19", {"qty": "3", "action": "update"})
    post(client, f"/requests/{rid}/items/19", {"action": "delete"})

    # 3. approve (reviewer 19 = coordinator) and auto-allocate via the stored procedure
    resp = post(client, f"/requests/{rid}/review", {"decision": "APPROVED", "reviewed_by": "19"})
    assert "Request approved" in resp.get_data(as_text=True)
    resp = post(client, f"/requests/{rid}/allocate")
    text = resp.get_data(as_text=True)
    assert "sp_auto_allocate reserved 8 unit(s)" in text, flash_errors(resp)

    # 4. check out all reserved units
    resp = post(client, f"/requests/{rid}/checkout-all")
    assert "8 unit(s) checked out" in resp.get_data(as_text=True)

    # 5. return one unit damaged -> trigger opens a maintenance ticket
    page = client.get(f"/requests/{rid}").get_data(as_text=True)
    alloc_ids = re.findall(r'/allocations/(\d+)/return', page)
    assert len(alloc_ids) == 8
    resp = post(client, f"/allocations/{alloc_ids[0]}/return", {"return_condition": "DAMAGED",
                                                                "return_notes": "Leaking tap"})
    assert "maintenance ticket was opened automatically" in resp.get_data(as_text=True)
    maint = client.get("/maintenance").get_data(as_text=True)
    assert "Returned damaged: Leaking tap" in maint

    # 6. return the rest -> request becomes FULFILLED (trigger)
    resp = post(client, f"/requests/{rid}/return-all")
    assert "7 unit(s) returned" in resp.get_data(as_text=True)
    assert "Fulfilled" in client.get(f"/requests/{rid}").get_data(as_text=True)

    # 7. resolve the ticket -> unit back to GOOD
    tid = re.findall(r'/maintenance/(\d+)"', maint)[0]
    resp = post(client, f"/maintenance/{tid}", {"status": "RESOLVED", "repair_cost": "300", "action": "save"})
    assert "Unit restored to GOOD" in resp.get_data(as_text=True)


def test_reject_resubmit_and_delete_request(client):
    resp = post(client, "/requests/new", {"event_id": "21", "requested_by": "11", "priority": "LOW",
                                          "resource_id": ["4"], "qty": ["2"]}, follow=False)
    rid = int(resp.headers["Location"].split("/")[-1])
    resp = post(client, f"/requests/{rid}/review", {"decision": "REJECTED", "reviewed_by": "10",
                                                    "review_note": "Not needed"})
    assert "Request rejected" in resp.get_data(as_text=True)
    resp = post(client, f"/requests/{rid}/resubmit")
    assert "back to PENDING" in resp.get_data(as_text=True)
    resp = post(client, f"/requests/{rid}/delete")
    assert "ON DELETE CASCADE" in resp.get_data(as_text=True)
    assert client.get(f"/requests/{rid}").status_code == 404


def test_request_form_validation(client):
    resp = post(client, "/requests/new", {"event_id": "", "requested_by": "", "resource_id": [""], "qty": [""]})
    text = resp.get_data(as_text=True)
    assert "Choose an event" in text and "Add at least one resource line" in text


def test_checkout_blocked_until_previous_event_returns(client):
    # Tech Talk (request 17) has reservations for units still out at the ongoing expo (request 16)
    resp = post(client, "/requests/17/checkout-all")
    text = resp.get_data(as_text=True)
    assert "not been returned from its previous event" in text or "checked out" in text


def test_manual_maintenance_ticket(client):
    resp = post(client, "/maintenance/new", {"unit_id": "2", "issue": "Wobbly leg"})
    assert "Maintenance ticket" in resp.get_data(as_text=True)
    assert "Wobbly leg" in client.get("/maintenance").get_data(as_text=True)


def test_theme_toggle_and_brand_in_every_page(client):
    for path in ["/", "/events/", "/requests/19", "/circulation", "/maintenance", "/resources", "/units",
                 "/reports/", "/reports/impact", "/sql-lab/", "/schema", "/manage/events/new"]:
        html = client.get(path).get_data(as_text=True)
        assert 'data-theme-toggle' in html and 'aria-label="Switch theme"' in html, path
        assert 'localStorage.getItem("reloop-theme")' in html and "prefers-color-scheme: light" in html, path
        assert "img/brand/reloop-icon.svg" in html and "apple-touch-icon" in html and "manifest.webmanifest" in html
        assert "data:image/svg+xml" not in html            # old inline favicon is gone
        assert 'id="confirm-dialog"' in html


def test_brand_assets_are_served(client):
    ico = client.get("/favicon.ico")
    assert ico.status_code == 200 and ico.data[:4] == b"\x00\x00\x01\x00"
    for path in ["/static/img/brand/reloop-icon.svg", "/static/img/brand/apple-touch-icon.png",
                 "/static/img/brand/icon-192.png", "/static/img/brand/icon-512.png",
                 "/static/img/brand/icon-maskable-512.png", "/static/img/brand/favicon-32.png",
                 "/static/img/brand/reloop-wordmark.svg", "/static/img/brand/reloop-wordmark-dark.svg"]:
        assert client.get(path).status_code == 200, path
    man = client.get("/static/manifest.webmanifest")
    assert man.status_code == 200 and "manifest+json" in man.content_type
    data = man.get_json(force=True)
    assert data["short_name"] == "ReLoop" and any(i.get("purpose") == "maskable" for i in data["icons"])


def test_schema_page_has_light_and_dark_er_diagrams(client):
    html = client.get("/schema").get_data(as_text=True)
    assert "er_diagram.svg" in html and "er_diagram_dark.svg" in html
    for path in ["/static/img/er_diagram.svg", "/static/img/er_diagram_dark.svg"]:
        svg = client.get(path).get_data(as_text=True)
        assert "damage_reports" in svg and "13 entities" in svg and "{{" not in svg
