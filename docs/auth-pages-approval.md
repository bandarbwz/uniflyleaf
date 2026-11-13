# Approved authentication screens

The approved local website entry is `web/landing/index.html`. Serve the `web` directory over HTTP. The frozen standalone landing preview is archived separately.

Each authentication screen has its own HTML entry under `web/auth/`: `sign-in/`, `sign-up/`, `reset-password/`, `verify-email/`, and `create-new-password/`. The screens share their logo, typography, motion, and session handling. The entrance sequence takes up to 505 ms and responds to the reduced-motion preference.

Starting chat or requesting a university requires authentication. The local request form previews selected files, and the chat destination is a placeholder for the upcoming chat design. Approval covers the interface. Real-account email delivery, verification codes, and production callback URLs still require end-to-end testing.
