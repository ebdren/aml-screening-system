# AML Request in Zoho: installation (Sandbox "SB.H")

Fully installed and run in the sandbox SB.H on 25 Dec 2026 with invented people: variable `aml_shared_secret`, functions `aml_screen` and `aml_sync`, and the workflow `AML Auto Screening` (create/edit, condition `AML Request NO contains AMLR`). End-to-end test passed: AMLR-0004 screened through the live Railway app and the result wrote back to Zoho. The `AML Sync` schedule is set to run daily at 08:00 PM Africa/Cairo. **Still untried in Zoho:** a wrong ID number, a wrong secret, Passport ID, and the overnight schedule firing on its own.

1. **Variable** `aml_shared_secret` (Setup > Developer Hub > Variables, single line). Value from Railway, `ZOHO_SHARED_SECRET`. Never send it with this file.
2. **Function `aml_screen`** (Automation).
3. **Workflow `AML Auto Screening`:** AML Requests, create or edit, repeat on every edit, condition AML Request Owner is the demo account, action `aml_screen` with `requestId` = AML Request Id.
4. **Function `aml_sync`** (Schedule), daily at 08:00 PM Africa/Cairo. Contains the demo owner and the first request id (`firstId` = 1 in the sandbox).

| Situation | Person: Status | Request: AML Status |
|---|---|---|
| Nobody on a list | Approved | Fully Approved |
| Match, number problem or failure, until the officer decides | Under Review | empty |
| Officer confirmed everybody | Rejected | Fully Rejected |
| Officer confirmed some | Rejected / Approved | Partially Rejected |

## Rules to know

- The system never writes Rejected by itself. Only a confirmed officer decision does.
- One person who is not approved stops the whole request.
- `Decision Status` belongs to Flow's blueprint "AML Request Process" and is never written. `AML Risk Tolerance` is not touched.
- Updates run with an empty trigger list, so they start no other automation and cannot loop.
- Submit Request starts Flow's rule "AMl Request Email". Ask who receives it before pressing it.
- `Rejection Reason` stays empty. Everybody who can open the request can read it.
- The owner condition and the first request id keep other people's requests out of the demo. Remove both only after the security review.
- Real deals are not placed on hold yet.
- Check Flow's function `update_aml_status`: its name suggests that it writes the same field.
