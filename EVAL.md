# Generalization eval v2
Freeze: redesign-a branch, code frozen after this commit.
| Library | System | Attempts | Code changes | Coverage notes |
|---|---|---|---|---|
| LA County | SirsiDynix | 2 | capture settle | avail 1.0 |
| Cerritos | Innovative | 3 | coverage validator | avail 0.85 |
| Long Beach | Vega | 2 | no | avail 1.0, repair fixed selector |
| Santa Monica | BiblioCommons | 1 | no | avail 0.91, clean |
| Pasadena | Vega | 1 | no | avail 1.0, clean |
| Anaheim | SirsiDynix | 1 | no | avail 0.9, clean |
| Glendale | BiblioCommons | template | no | avail 1.0, 0 model calls, 11.3s |
| Burbank | SirsiDynix | template | template author fix | avail 1.0, 0 model calls, 10.6s |
| Rebuild all 8 | 4 systems | template | Sirsi avail optional | 8/8 pass, 0 model calls |
| Rebuild B seeds | 4 systems | model | Cerritos 1 repair | 3 clean, 1 repair |
| Rebuild B templates | Anaheim/Burbank/Pasadena/Glendale | template | no | avail 0.9-1.0, 0 model calls |
| Orange County | SirsiDynix | template | Cloudflare Turnstile bot wall | unsupported headless |
| San Diego | Vega | template | no | avail 1.0, 0 model calls, 11.6s |

## Cleanup verification

- Config schema cleaned up to slug, url_template, and result_selector, with no config version field.
- Offline tests cover config loading, snapshot pruning, tool running, setup, validation, detection, prompts, CLI, MCP wrappers, and every saved config/template.
- Interactive system test removes Glendale, Cerritos, and the Innovative template, rebuilds Glendale from the BiblioCommons template with 0 model calls, then rebuilds Cerritos through the LLM prompt/draft/save flow.
- System test intentionally sabotages the first Cerritos draft availability pattern, so the repair prompt path has to work before the config can save.
- Validator rejects polluted availability values like BRA CHECK SHELF, not just values with no status keyword.
