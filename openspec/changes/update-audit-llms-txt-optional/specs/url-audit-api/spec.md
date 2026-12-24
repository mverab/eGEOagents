## MODIFIED Requirements

### Requirement: llms.txt Check

`llms_txt` SHALL fetch `<origin>/llms.txt` as an optional check.
- `pass`: the response is 200 (any content type) or 404. When the file is missing (404) or the response is HTML (soft 404), `evidence` SHALL say that `/llms.txt` is optional, and the check SHALL have no `fix`.
- `unverifiable`: any other result.

#### Scenario: Published llms.txt

- **WHEN** `/llms.txt` returns 200 with `Content-Type: text/plain`
- **THEN** `llms_txt` is `pass` with evidence naming the content type and no `fix`

#### Scenario: Missing llms.txt

- **WHEN** `/llms.txt` returns 404
- **THEN** `llms_txt` is `pass` with no `fix`
- **AND** `evidence` says `/llms.txt` is optional

#### Scenario: Soft-404 HTML page

- **WHEN** `/llms.txt` returns 200 with `Content-Type: text/html`
- **THEN** `llms_txt` is `pass` with no `fix`
- **AND** `evidence` notes the likely soft 404 and that `/llms.txt` is optional
