# AML Screening Demo: handover to Flow Tech House

Demo build, 22 December 2026. Zoho integration deployed and tested end-to-end 25 December 2026. It is not ready for real customers. Flow Tech House owns the expert code and security review, Zoho, errors, support and liability.

## Deployment status (25 December 2026)

Deployed to the Zoho CRM Sandbox **SB.H** and connected to the live Railway app. All four Zoho pieces are installed and were run against invented people:

| Piece | State |
|---|---|
| Variable `aml_shared_secret` | Set in Zoho; matches Railway `ZOHO_SHARED_SECRET` |
| Function `aml_screen` | Installed; runs on the workflow and by hand |
| Function `aml_sync` | Installed; `firstId` set to 1 for the sandbox |
| Workflow `AML Auto Screening` | On create/edit, condition `AML Request NO contains AMLR` |
| Schedule `AML Sync` | Daily, 08:00 PM Africa/Cairo |

**End-to-end test passed.** AMLR-0004 (two beneficiaries) → Railway `/api/zoho/screen-batch` → the officer Review Queue showed Mahmoud Ahmed Elsayed (national ID 29001011234567) as a possible match to the official Egyptian list EG-1A772240, ref AR-1001. Status wrote back to Zoho as Under Review (correct: a possible match waits for the officer). Both list-refresh buttons (Egyptian via the AI agent, UN via XML) were run from the dashboard and logged.

Secrets (`ZOHO_SHARED_SECRET`, `OFFICER_PASSWORD`, `BD_PASSWORD`, `ANTHROPIC_API_KEY`, `BROWSER_USE_API_KEY`) live in the Railway dashboard and the Zoho variable. The values are **not** in this package; Islam holds them and will share them separately. Rotate them before real use.

## What must be decided first

1. **"Last 5 digits" cannot work.** The official Egyptian file of 10 November 2026 shows only the **last 4** digits of the national ID. The demo compares the digits that are visible.
2. **No name match may be Clear only because a number is missing.** The demo sends it to the officer. The AML officer must approve this rule.
3. **Same name, different visible digits:** review (demo rule) or Clear? AML officer.
4. **Limits proposed for the demo:** reject an update that loses more than 10% of its records; no Clear from a list not confirmed for 48 hours. AML officer.
5. **Tipping off:** BD sees Match or Possible match without details, and a hold message without a reason. Legal should confirm that even this is allowed.

## What works

| Agreed test | Result |
|---|---|
| T1 Different spelling is never Clear | 100 of 100 prepared variants found the right record |
| T2 Customers on no list | 93 of 100 Clear, slowest under 1 second |
| T3 Same name without a number goes to the officer | Pass |
| T4 Incomplete or broken file changes nothing and is logged | Pass |
| T5 Existing customer is held, after a list update or a manual ban | Pass |
| T6 Decision needs a reason; the log cannot be edited in the app | Pass |
| T7 BD sees the result only | Pass |
| Edge 1 Old list or failure is never Clear | Pass |
| Edge 2 Company or foreigner without a national ID | Pass |

47 automated tests. The T1 variants were written by the same AI that wrote the rules, so the AML officer should add cases from real work. T2 customers have unusual made-up family names. With common first names only, more people need review: 19 of 150 four-part names and 31 of 150 three-part names. Ask BD for the full name and the national ID.

## Lists

| List | Records in demo | How it arrives |
|---|---|---|
| UN Security Council | 1,008 | Official XML, plain code. It includes the four UN lists on the mlcu.org.eg page (Al-Qaida and ISIL, 1718, 1988, 1737) |
| Official Egyptian list | 3,723 after merging repeated entries | Excel from mlcu.org.eg |
| Local list | 60 | Invented, for the demo situations |

For the Egyptian list, plain code looks for the file link. If the page changes, Claude picks from the links on the page, then Browser Use opens the page. AI returns a link and nothing else. Code accepts only an Excel file on the official site. The officer can also upload the file by hand.

## Not tested

- Claude and Browser Use with real keys in the automated tests. Tests use stand-ins. (The buttons were run by hand from the live dashboard on 25 Dec.)
- The Deluge functions were run in the sandbox SB.H, not yet in production Zoho. Still untried there: a wrong ID number, a wrong secret, Passport ID, and the schedule firing on its own overnight.
- Live downloads from the demo itself. The files were fetched separately. From the laptop, the first automatic fetch of the Egyptian list found no file; the likely cause is the site firewall, which also refused a request during the build. The demo now recognises a refusal, stops, and asks the officer to upload the file by hand. **The daily automatic update of this list depends on permission from the unit.**
- Windows start file, many users at once, and a security test.

## Known limits

- A nickname of one word is not enough to flag a person. About 440 UN nicknames are ignored for this reason.
- Names in scripts other than Arabic and Latin go to manual review.
- A name found only as father and grandfather inside a longer name is not flagged when the listed name has two words.
- The Egyptian file has no record numbers. If the unit corrects a spelling, the old record waits for a lift decision and the new one appears as added.
- A person who was Clear and is banned later is caught only if they are in the customer table. Old requests are not checked again.
- The log is protected inside the app and shows tampering, but someone with access to the server could replace the whole file.

## Needed before real use

- Real sign-in with roles. The online demo has one password per role. Real use needs a named account per person and two-step sign-in.
- PostgreSQL, encryption, backups with a tested restore, monitoring at 06:00, and a decision on where data is stored.
- Moving the current Excel records, and a first check of all current customers.
- Writing holds to real Zoho deals.
- Two to four weeks beside the current Excel process, with every difference explained.
- A written answer on who is responsible if a name is missed.
- A measured AI cost. The demo caps one browser run at $0.50.
- Written confirmation that AI tools may be used, kept with the contract.
