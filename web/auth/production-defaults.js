// Public configuration only. Existing production destinations and SDK namespace are unchanged.
export default {
  "environment": "production",
  "supabaseUrl": "https://qxowsytjuqrlwxdlkexk.supabase.co",
  "publishableKey": "sb_publishable_yUbLWe642jj0RGlz1ig1ZQ_0o8KF8hu",
  "apiOrigin": "https://university-handbook-pilot.onrender.com",
  "siteOrigin": "https://uniflyleaf.vercel.app",
  "allowedOrigins": [
    "https://uniflyleaf.vercel.app",
    "https://university-student-assistant.vercel.app"
  ],
  "authRedirectUrls": [
    "https://uniflyleaf.vercel.app/auth/",
    "https://uniflyleaf.vercel.app/auth/?flow=recovery",
    "https://university-student-assistant.vercel.app/auth/",
    "https://university-student-assistant.vercel.app/auth/?flow=recovery"
  ],
  "storageKey": "sb-qxowsytjuqrlwxdlkexk-auth-token"
};
