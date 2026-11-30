# NetPulse Project Conventions

## Stack and layout
- Backend: FastAPI modules under `app/`.
- Frontend: React + TypeScript + Vite under `frontend/`.
- The backend API runs at `http://localhost:8000`; Vite runs at `http://localhost:5173`.

## Frontend conventions
- Keep HTTP calls in `frontend/src/api/` and use `VITE_API_BASE_URL` from `frontend/.env`.
- Match request and response types to the Pydantic models in `app/models.py` and routes in `app/routes/devices.py`.
- Use functional components and explicit loading, empty, and error states for API-driven views.
- Do not hardcode the backend URL in UI components.
- Never commit `.env` files; update `.env.example` when adding environment variables.

## Backend conventions
- Keep HTTP concerns in routes, business rules in services, and persistence in repository implementations.
- Preserve the `DeviceRepository` contract when adding or changing storage backends.