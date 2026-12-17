# SecretSender Frontend

React + TypeScript + Vite dashboard for the SecretSender backend.

## Run

    npm install
    npm run dev      # http://localhost:5173
    npm run build    # type-check + production build

## Configuration

The API base URL is read from `VITE_API_BASE` (default `http://localhost:8000`).
Copy `.env.example` to `.env` to override. The app calls `${VITE_API_BASE}/api/v1/...`,
so the backend must allow CORS from the dev origin (http://localhost:5173).
"Connect Gmail" navigates the browser to `${VITE_API_BASE}/api/v1/auth/google`.

## Layout

`src/components`, `src/pages`, `src/services/api.ts` (typed client), `src/types`.
