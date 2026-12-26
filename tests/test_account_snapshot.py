from src import account_snapshot



def test_snapshot_redacts_mixed_safe_and_personal_text():
    html = """
    <html><body>
      <div>Due 1/5/27</div>
      <div>Title Firefight</div>
      <div>Account for Jane Patron</div>
      <div>Items on Hold: 0</div>
      <div>Ready for Pickup: 0</div>
      <input type="hidden" value="secret">
      <div aria-hidden="true">Checkouts</div>
    </body></html>
    """
    snapshot = account_snapshot.snapshot_tree(html)
    assert "1/5/27" not in snapshot
    assert "Firefight" not in snapshot
    assert "Jane Patron" not in snapshot
    assert "secret" not in snapshot
    assert "Items on Hold" in snapshot
    assert "Ready for Pickup" in snapshot
    assert snapshot.count("Checkouts") == 0


def test_snapshot_keeps_distinct_tabs_with_same_class():
    html = """
    <html><body>
      <a class="ui-tabs-anchor" href="#checkoutsTab">Checkouts</a>
      <a class="ui-tabs-anchor" href="#holdsTab">Holds</a>
      <a class="ui-tabs-anchor" href="#finesTab">Fines</a>
      <a class="ui-tabs-anchor" href="#accountTab">Account</a>
    </body></html>
    """
    snapshot = account_snapshot.snapshot_tree(html)
    assert "#checkoutsTab" in snapshot
    assert "#holdsTab" in snapshot
    assert "#finesTab" in snapshot
    assert "#accountTab" in snapshot
