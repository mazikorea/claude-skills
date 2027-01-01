# Safety and release workflow

## Stages and approval gates

| Stage | Allowed actions | Exit evidence | Approval needed |
|---|---|---|---|
| Discovery | Public audit, source read, inventory | issue list, source map | No |
| Figma demo | Tokens, components, screens, prototype | screenshots, node readback | No |
| Implementation | Backup and cloned-skin edits only | clone preview and diff | Login/OTP only if required |
| Pre-release QA | Responsive and flow tests on clone | QA matrix PASS or documented WARN | No |
| Release | Switch representative skin | explicit user approval | Yes |
| Live verification | Read-only smoke tests and screenshots | live PASS | No |
| Rollback | Restore previous representative skin | failure evidence and user direction, unless immediate safety restoration was pre-authorized | Yes |

## Backup manifest

Record timestamp, mall ID, PC skin ID, mobile skin ID, representative status, exported HTML/CSS/JS path, image backup path, and checksum or file count. Keep the previous representative skin unchanged until live verification passes.

## Insert-tag gate

Cafe24 injects its own head block after every literal head tag in skin source, including ones inside JS strings and comments. Run this gate for every skin file save, in a clone or live, one line or many.

1. Download the current server file as `before.html` and prepare the edited copy as `after.html`.
2. `python3 scripts/check_insert_tags.py check --base before.html --target after.html --receipt gate.json`. Exit 0 is PASS, 1 is FAIL, 2 is a usage or read error. Only exit 0 may continue. For a file that does not exist yet, use `--new` instead of `--base`.
3. Immediately before saving, download the server file again and run `python3 scripts/check_insert_tags.py verify --receipt gate.json --target after.html --current now.html`. It fails if the edited copy changed after the check or someone else changed the server file.
4. Save once. Download the saved file and run `verify --receipt gate.json --target saved.html` as the readback.
5. A save script must call step 3 itself and stop on a non-zero exit, before it sends the save request.

The gate only reads local files. It does not replace the live check: confirm the real Cafe24 response on PC and mobile.

## Preview contract

The preview must use the cloned skin and real Cafe24 modules/data where safe. Label mocked content. Include URLs for homepage, product list, product detail, search, cart, login entry, and collection page.

## Release contract

Before asking for approval, show the clone preview, change summary, QA result, known limitations, release action, and rollback target. After approval, switch once, verify live, and stop further live changes if verification fails.

## Situation report

Include objective, last known-good state, failed target/action, exact error, distinct recovery attempts, what was ruled out, preserved artifacts, user boundary if any, and safest next options.
