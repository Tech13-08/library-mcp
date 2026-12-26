from src import account_prompt


def test_account_snapshot_redacts_personal_text():
    html = """
    <html><body>
      <nav>Jane Patron 123456789</nav>
      <a href="#checkoutsTab" class="ui-tabs-anchor">Checkouts</a>
      <table id="myCheckouts_checkoutslistnonmobile_table">
        <tr><th>Title / Author</th><th>Date Due</th></tr>
        <tr class="checkoutsLine">
          <td class="checkoutsBookInfo">
            <a class="hideIE" href="#">Firefight</a>
            <div class="checkouts_author">Sanderson, Brandon,</div>
          </td>
          <td class="checkoutsDueDate">1/5/27</td>
        </tr>
      </table>
      <input id="j_password" type="password" value="secret">
    </body></html>
    """
    snapshot = account_prompt.account_snapshot_tree(html)
    assert "Checkouts" in snapshot
    assert "Title / Author" in snapshot
    assert "checkoutsLine" in snapshot
    assert "Firefight" not in snapshot
    assert "Sanderson" not in snapshot
    assert "1/5/27" not in snapshot
    assert "Jane Patron" not in snapshot
    assert "123456789" not in snapshot
    assert "secret" not in snapshot


def test_build_account_prompt_contains_schema_and_snapshots():
    prompt = account_prompt.build_account_prompt(
        "Cerritos Library",
        "cerritos-library",
        "innovative",
        {"login": "form#login", "checkouts": "table.checkouts"},
    )
    assert "Catalog system: innovative" in prompt
    assert "Return only YAML" in prompt
    assert "## Snapshot: login" in prompt
    assert "table.checkouts" in prompt
