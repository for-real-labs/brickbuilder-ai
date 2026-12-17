# BrickBuilder mobile (Expo, iOS-first)

This is a deliberately thin Expo shell around the production BrickBuilder web
app. The generation form, generation/model view, order flow, dashboard, and
block editor all run from the existing React web code. The mobile project adds
only native presentation concerns:

- iOS safe-area and status-bar handling
- an edge-to-edge iOS web view with navigation in the web app and swipe-back gestures
- a small native navigation toolbar on Android
- persistent web authentication and browser storage
- image/file upload support through the system picker
- WebGL support for the model viewer and block editor
- external-link safety, loading/error states, and offline feedback

There is no duplicated generation, ordering, authentication, or editing
business logic. Apple subscriptions add a native StoreKit bridge; see
[release setup](../docs/apple-subscriptions.md). Deploying the web app updates those features for both web and
mobile users.

Google OAuth is hidden inside the native shell. The existing email-code flow is
used instead, because Google blocks many embedded browser sign-ins and offering
a third-party login on iOS can require Sign in with Apple. Google remains
available on the normal website.

## Run locally

Use Node 22.13 or newer (an even-numbered Node release supported by the current
React Native toolchain).

```sh
cd mobile
npm install
npm test
npm run typecheck
npm run ios
```

The default URL is `https://brickbuilder.ai`. To test another HTTPS deployment,
copy `.env.example` to `.env.local` and change `EXPO_PUBLIC_WEB_APP_URL`.
`http://localhost:<port>` is also accepted for an iOS Simulator.

Because this app includes native modules, use an iOS Simulator/development
build. Expo Go does not include the Apple purchase module. A production EAS build does not depend on a locally running
web server.

## EAS and TestFlight

The profiles mirror the setup used by Session Galaxy:

- `development`: development client for devices
- `preview`: internal iOS Simulator build
- `feedback`: exact-commit App Store build used by the change-request workflow
- `production`: signed App Store build with an auto-incremented build number

One-time setup:

1. Confirm that `ai.brickbuilder.app` in `app.json` is the bundle identifier
   registered in your Apple Developer and App Store Connect accounts. Change it
   before the first release if you prefer a different identifier.
2. Install and authenticate EAS CLI: `npm install -g eas-cli && eas login`.
3. Confirm the existing EAS project ID in `app.json` is available to the Expo
   account that will build the app.
4. Create the app record in App Store Connect with the same bundle identifier.

Build and submit:

```sh
cd mobile
eas build --platform ios --profile production
eas submit --platform ios --latest
```

EAS can manage the distribution certificate and provisioning profile. The
submitted build appears in TestFlight after Apple finishes processing it.

## In-app change requests

For signed-in users on the private change-request allowlist, the web profile menu
offers **Request an app change** (also available in the Android toolbar).
It opens the same React form and Supabase Edge Function used
by the website; the native app does not duplicate submission or approval
logic.

An iOS request starts Copilot on a branch from `staging`. When the pull request
is complete, GitHub Actions waits for the matching Vercel preview, builds an
Expo binary that embeds that exact branch, submits it to the configured
TestFlight internal group, and emails the requester only after Apple reports
the build as available. The build carries the request ID, branch, and commit
SHA so approval and revision requests are checked against the artifact being
tested.

Repository configuration for that automation:

- Secret `EXPO_TOKEN`: Expo personal access token for the project owner.
- Variable `TESTFLIGHT_GROUP`: App Store Connect internal group name, such as
  `Team (Expo)`.
- Secret `CHANGE_REQUEST_EVENT_SECRET`: shared with the Supabase Edge Function.

The Edge Function also needs `CHANGE_REQUEST_TESTFLIGHT_URL`, set to the app's
TestFlight invitation URL. See `docs/feedback-agent-flow.md` for deployment
order and database migration details.

Before production review, complete App Store Connect's privacy questionnaire
for uploaded images, account data, purchases, and analytics; add support and
privacy-policy URLs; and provide a review account or explain the email-code
login flow in the review notes. Since the app renders server-hosted features,
keep `https://brickbuilder.ai` available during review.

## App Store release materials

Find the App Store listing text, artwork, preview videos, release records, and
design tools in Google Drive under **BrickBuilder / assets / App Store release
files**. Extract both ZIPs into `mobile/` to restore the `app-store/` directory
and open `app-store/review.html`.

For upload-ready screenshots and the review image archive, use **BrickBuilder /
assets / App Store screenshots**. The restored `app-store/screenshots/README.md`
explains where each export goes and how to regenerate it.

The Expo build uses the app configuration and assets under `mobile/` and
excludes the optional `app-store/` workspace.
