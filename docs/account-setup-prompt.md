# Account setup prompt

Use this prompt with an LLM to create an account config for a library that does not have one yet.

First capture redacted snapshots:

    uv run python -m src.cli account-snapshot <library>

Then paste this prompt, the snapshot file, and account_configs/la-county-library.yaml as the example config into your LLM.

Prompt:

    Write an account config YAML for this library.

    Rules:
    - Return only YAML.
    - Use exactly this shape:
      account_url: https://...
      login:
        open_selector: ...
        username_selector: ...
        password_selector: ...
        submit_selector: ...
      logged_in_texts:
        - ...
      tabs:
        checkouts: ...
        holds: ...
      checkouts:
        table_selector: ...
        row_selector: ...
        fields:
          title:
            selector: ...
          author:
            selector: ...
            pattern: ...
          call_number:
            selector: ...
          renew_count:
            selector: ...
          due_date:
            selector: ...
      holds:
        panel_selector: ...
        items_label: Items on Hold
        ready_label: Ready for Pickup
    - Do not invent classes, ids, or text that are not in the snapshots.
    - Field selectors are relative to one checkout row.
    - row_selector must match one checkout item, not the whole table.
    - title and due_date fields are required.
    - open_selector may be null if the account URL opens the login form directly.
    - tabs.checkouts and tabs.holds must be clickable tab/link selectors.
    - holds.panel_selector must contain the holds counts or holds list after opening the holds tab.
    - logged_in_texts must be visible generic account labels from the snapshots, not copied examples.
    - If a required selector cannot be determined from the snapshots, return only: CANNOT

Save the model YAML to the draft path printed by account-snapshot, then validate it:

    uv run python -m src.cli account-save <library> drafts/<slug>-account.yaml --expect-checkouts <count> --expect-holds <count>

If validation fails, paste the validation errors, the previous YAML, and the snapshot file back into your LLM and ask it to repair the YAML. Do not paste credentials, session files, vault files, or unredacted page HTML into an LLM.
