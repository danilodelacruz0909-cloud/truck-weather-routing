# GitHub Pages deployment

This repository contains a **React/Vite frontend** and a **Django API**. GitHub Pages
hosts **only static files**, not Python/Django. The current full-stack Render
deployment remains available at https://truck-weather-routing-gx4h.onrender.com.

## Configure GitHub Pages

1. In **Settings → Pages**, select **Build and deployment → GitHub Actions**.
2. In **Settings → Secrets and variables → Actions → Variables**, add:
   - Name: `VITE_API_BASE_URL`
   - Value: `https://truck-weather-routing-gx4h.onrender.com` (or your own running Django API origin).
3. Set the Django backend's `CORS_ALLOWED_ORIGINS` environment variable to
   `https://danilodelacruz0909-cloud.github.io` (add other allowed origins comma-separated).
   Redeploy the backend when changing its environment.
4. Merge the GitHub Pages change into `main`, then visit **Actions** and run
   **Deploy frontend to GitHub Pages** if needed.
5. Verify both the page and routing/geocoding requests in the browser.

Expected frontend URL:
https://danilodelacruz0909-cloud.github.io/truck-weather-routing/

The workflow installs dependencies using `npm ci`, type-checks with
`npm run build`, and uploads `frontend/dist` to GitHub Pages.

## Important

The app makes requests to `/api/plan`, `/api/heatmap`, `/api/geocode` and
`/api/weather`. The frontend routes these to the configured Django API origin.
An empty `VITE_API_BASE_URL` will produce a page that loads but whose API
features fail. Vite injects this variable **at build time**.

If your backend has CSRF/origin protection enabled, configure its trusted
origins as appropriate and do not disable security checks just to make Pages work.
The API may still be unavailable because of an idle free-hosting instance,
upstream weather-provider quotas, or provider outages.
