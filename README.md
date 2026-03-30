# safenote

CLI tool to generate YC SAFE (Simple Agreement for Future Equity) note PDFs — signed with your signature image, with today's date auto-filled.

## Install

```bash
pip install reportlab Pillow PyYAML
chmod +x safenote
```

Optionally symlink or copy `safenote` somewhere on your `$PATH`.

## Setup

```bash
./safenote init
```

This creates `~/.safenote.yml` with your company and signer info:

```yaml
company:
  name: "Acme Inc."
  state_of_incorporation: "Delaware"
  address: "123 Main St, San Francisco, CA 94105"
  email: "founder@acme.com"

signer:
  name: "John Smith"
  title: "CEO"
  signature_image: "~/signature.png"

defaults:
  type: "valuation_cap"
  governing_law: "Delaware"
```

## Usage

### Named parameters

```bash
# Valuation cap only (most common)
./safenote --type valuation_cap --purchase-amount 100K --valuation-cap 10M \
           --investor-name "Jane Doe" --investor-type individual

# Cap and discount, entity investor
./safenote --type cap_and_discount --purchase-amount 250K --valuation-cap 8M \
           --discount 20 --investor-name "Alice Park" \
           --investor-title "Managing Partner" \
           --investor-entity "Venture Fund LLC" \
           --investor-type entity

# Discount only
./safenote -t discount -a 50K -d 20 -n "Bob Lee" -o bob_safe.pdf

# MFN (no cap, no discount)
./safenote -t mfn -a 375K -n "YC" --investor-type entity \
           --investor-entity "Y Combinator" --investor-title "Partner"
```

### Pipe JSON via stdin

```bash
echo '{
  "type": "valuation_cap",
  "purchase_amount": "500K",
  "valuation_cap": "12M",
  "investor_name": "Alice",
  "investor_type": "individual"
}' | ./safenote --stdin

# Or from a file
cat deal.json | ./safenote --stdin -o deal_output.pdf
```

### Money format shortcuts

All money fields accept flexible formats:

| Input          | Parsed as     |
|----------------|---------------|
| `100000`       | $100,000      |
| `100K`         | $100,000      |
| `1.5M`         | $1,500,000    |
| `$1,000,000`   | $1,000,000    |
| `10_000_000`   | $10,000,000   |

### SAFE types

| `--type`           | Description                              |
|--------------------|------------------------------------------|
| `valuation_cap`    | Post-Money Valuation Cap, no Discount    |
| `discount`         | Discount only, no Valuation Cap          |
| `cap_and_discount` | Post-Money Valuation Cap and Discount    |
| `mfn`              | MFN, no Valuation Cap, no Discount       |

### All flags

| Flag                  | Short | Description                                    |
|-----------------------|-------|------------------------------------------------|
| `--type`              | `-t`  | SAFE type                                      |
| `--purchase-amount`   | `-a`  | Investment amount                              |
| `--valuation-cap`     | `-c`  | Post-money valuation cap                       |
| `--discount`          | `-d`  | Discount rate as % (e.g. `20` for 20%)         |
| `--safe-cap`          |       | Aggregate SAFE cap for the series              |
| `--investor-name`     | `-n`  | Investor's printed name                        |
| `--investor-title`    |       | Investor's title (for entity signers)          |
| `--investor-entity`   |       | Entity investor represents                     |
| `--investor-type`     |       | `individual` or `entity`                       |
| `--investor-email`    |       | Investor email (for notices section)            |
| `--investor-address`  |       | Investor address (for notices section)          |
| `--date`              |       | Override date (default: today, `YYYY-MM-DD`)   |
| `--governing-law`     |       | Governing law state (default: from config)     |
| `--output`            | `-o`  | Output PDF filename                            |
| `--signature`         | `-s`  | Override signature image path                  |
| `--config`            |       | Override config file path                      |
| `--stdin`             |       | Read all fields as JSON from stdin             |

## What the PDF contains

The generated PDF follows the standard YC post-money SAFE template structure:

- **Preamble** — purchase amount, date, company name, valuation cap/discount terms
- **Section 1: Events** — Equity Financing, Liquidity Event, Dissolution Event conversion mechanics
- **Section 2: Definitions** — all standard SAFE defined terms
- **Section 3: Company Representations**
- **Section 4: Investor Representations**
- **Section 5: Miscellaneous** — amendment, notices, governing law, severability
- **Signature page** — your signature image + printed name/title/date pre-filled; investor side left blank for countersigning

## Files

```
safenote          # CLI entrypoint (chmod +x)
safenote_pdf.py   # PDF generation module
setup.py          # optional pip install
```

## Disclaimer

This tool generates documents based on the publicly available YC SAFE templates. It is not legal advice. Have your lawyer review any SAFE before signing.
