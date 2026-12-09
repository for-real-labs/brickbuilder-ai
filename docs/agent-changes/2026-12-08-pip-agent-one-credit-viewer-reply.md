# Pip agent · One-credit reply for a picture of the selected set

When someone asks to see a picture of the current set, the builder chat replies “Your set is already visible in the 3D viewer.” The price is shown by the model composer and the reply costs one BrickBuilder credit. Opening the viewer remains free. A missing model prompts the user to open one. A genuine edit still uses the edit workflow.

This replaces the separate picture in chat. The viewer already displays the selected revision. The reply creates no image, generation record or model version. A signed-in wallet pays from its available monthly or purchased credits. A successful debit and its history entry share one database transaction. Retrying an unanswered request with its receipt returns the same reply for the original charge.

In local phone and desktop Chrome checks, the reported wording produced the viewer reply. The test wallet went from five to four credits on the first request and from four to three on the second. The requests started zero builds. Local PostgreSQL tests also covered concurrent retries of one receipt, distinct requests competing for the last credit and rejection at zero balance. No customer account was charged. Hosted rollout requires the wallet migration and the matching backend and frontend release.

See [the viewer reply](../../backend/src/requests/buildBuddy.py), [wallet migration](../../supabase/migrations/20261208010000_viewer_reply_credit.sql) and [browser request](../../frontend/src/services/buildBuddyApi.ts).
