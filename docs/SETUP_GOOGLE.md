# Connect Gmail: one-time Google Cloud setup

The app sends the emails you approve from **your own Gmail**. To allow that, you create a
small "OAuth app" in Google Cloud. It is free and takes about 10 minutes.

What the app can do with it: **send email only** (scope `gmail.send`). It cannot read,
delete or search your mailbox. Your Gmail password never reaches the app; Google handles
the sign-in. The tokens Google gives are stored encrypted (key `TOKEN_ENCRYPTION_KEY`).

## 1. Create the project and turn on the Gmail API

1. Go to <https://console.cloud.google.com/> and sign in with the Gmail account you will send from.
2. Top bar → project picker → **New project** → name it `Job Applier` → **Create**, then select it.
3. Menu → **APIs & Services → Library** → search **Gmail API** → **Enable**.

## 2. Consent screen (Google Auth Platform)

1. Menu → **APIs & Services → OAuth consent screen** (newer consoles call it **Google Auth Platform**) → **Get started**.
2. App name `Job Applier`, support email = your address → **Audience: External** → contact email → agree → **Create**.
3. **Data access → Add or remove scopes** → tick `.../auth/gmail.send` (and `openid`, `.../auth/userinfo.email`) → **Update → Save**.
4. **Audience** → choose one (PLAN risk R4):
   - **In production** (recommended): you connect once. Google shows "Google hasn't verified this app";
     click **Advanced → Go to Job Applier (unsafe)**. It is your own app, so this is expected.
   - **Testing**: add your address under **Test users**. Simpler, but Google expires the
     connection every **7 days**; the app then asks you to connect again.

## 3. Create the OAuth client

1. **Clients** (or **Credentials → Create credentials → OAuth client ID**) → type **Web application**.
2. **Authorized redirect URIs** → add exactly:

   ```
   http://localhost:8000/api/v1/integrations/google/callback
   ```

3. **Create**. Copy the **Client ID** and **Client secret**.

## 4. Put them in `.env`

```
GOOGLE_CLIENT_ID=....apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=GOCSPX-...
# only if you registered a different redirect URI above:
# GOOGLE_REDIRECT_URI=http://localhost:8000/api/v1/integrations/google/callback
```

`TOKEN_ENCRYPTION_KEY` must also be set (see `.env.example`). If you ever change it, saved
Gmail connections can no longer be read: just connect again.

Restart the API (`docker compose up -d --build api`, or restart uvicorn).

## 5. Connect

1. Open the app at **http://localhost:5173** (use `localhost`, not `127.0.0.1`: the login
   cookie must match the redirect address) → **Settings** → **Connect Gmail**.
2. Choose your account, keep **"Send email on your behalf"** ticked, and allow.
3. You come back to Settings with "Gmail is connected" and your address shown.

**Disconnect** in Settings revokes the access at Google and deletes the saved tokens. You can
also remove it at <https://myaccount.google.com/permissions>.

## If something goes wrong

| What you see | Fix |
|---|---|
| Google: `redirect_uri_mismatch` | The URI in step 3 must match `GOOGLE_REDIRECT_URI` exactly (http, `localhost`, port 8000, no trailing slash). |
| Google: `access_denied` / "app not verified" with no Advanced link | App is in Testing and your address is not a test user, or the scope was not added in step 2.3. |
| Settings: "Log in to the app first" | You started on `127.0.0.1` but Google returned to `localhost` (or the reverse). Use `localhost` for both. |
| Settings: "Permission to send email was not given" | You unticked the send box. Connect again and leave it ticked. |
| "Gmail access has expired or was removed" when sending | Testing mode's 7-day limit, or access was removed at Google. Connect again. |
| "Google rejected the client id or secret" | Re-copy both values into `.env` and restart the API. |
