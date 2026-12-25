# Contributing

## Both sides
- Use clear variable names, such as `face_encoding` instead of `fe`.
- Return errors as structured JSON.
- Keep secrets, API keys and database credentials in environment variables, never in code.
- Student photos and face encodings are sensitive. Keep them only as long as needed.

## Frontend (`frontend/`)
- Use the App Router (`app/`), functional components and hooks.
- Style with Tailwind CSS, not inline CSS. Use Lucide React for icons.
- Type all props and API responses.

## Backend (`backend/`)
- Use FastAPI route decorators, and Pydantic models for requests and responses.
- Run heavy OpenCV work in `BackgroundTasks` so it does not block requests.
- Use Pandas for CSV files.
