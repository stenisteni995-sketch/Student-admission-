# Deploy free (Neon database + Render website)
Use a computer for steps 2 and 3 (folder upload is awkward on a phone).

1. Database: sign up at https://neon.com (Free plan), create a project (Singapore region if you are in India), press **Connect** and copy the connection string (`postgresql://...sslmode=require`). Keep it secret.
2. Code: unzip the project. At https://github.com create a new private repository, choose **uploading an existing file**, drag in everything inside the unzipped folder and commit. `app.py` and `render.yaml` must be at the top level. Never upload `.env` or a `.db` file.
3. Website: sign up at https://render.com with GitHub. Choose **New > Blueprint** and select the repository. Fill in:
   - `DATABASE_URL`: the Neon string
   - `ADMIN_EMAIL`: your admin login
   - `ADMIN_PASSWORD`: a long, unique password
   - `GEMINI_API_KEY`: from Google AI Studio, or leave empty
4. Optional, before step 3: add `region: singapore` under `plan: free` in `render.yaml` if you chose Singapore in Neon.
5. Press **Apply**. When the service shows **Live**, open its `https://....onrender.com` link.
6. Android: open the link in Chrome, then menu > **Add to Home screen**.

## Check persistence
Register a test student, upload a document, then in Render choose **Manual Deploy > Restart service**. Log in as admin: the application and document should still be there.

## Limits
- The site sleeps after 15 idle minutes; the next visit takes about a minute. Open it before your demo.
- Neon Free has 1 GB storage (documents included); uploads are limited to 2 MB each.
- Image files are flagged for manual review on Render, because Tesseract OCR is not installed there.
- Changing `ADMIN_PASSWORD` later does not change an existing admin account.
- This is a college demo: use made-up names and sample documents, never real ID proofs.

## Updating
Upload the changed files to GitHub; Render redeploys automatically.
