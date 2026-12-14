# Streamlit Community Cloud Deployment

ThermoLab's Streamlit frontend runs the existing mathematical engine directly in the app process. It does not depend on a backend hosted at `localhost:8000`, and no `API_URL` secret or external API service is required.

## Deploy the Streamlit app

1. Push the project to a GitHub repository accessible to Streamlit Community Cloud.
2. In Community Cloud, create an app from that repository and select the branch containing the project.
3. Set **Main file path** to `app.py` at the repository root.
4. Deploy. Community Cloud installs the packages listed in `requirements.txt`.

No Streamlit secrets are required for the current application.

## If deployment logs show Uvicorn

A traceback mentioning Uvicorn importing `backend.main:app` means the deployed process is starting the standalone API instead of the Streamlit frontend. The repository has no Uvicorn startup configuration; that command is only for local API development.

In the Streamlit Community Cloud app settings, confirm that:

- The selected repository and branch contain the project root, including both `app.py` and the `backend/` directory.
- **Main file path** is `app.py`, not `backend/main.py` or `backend.main:app`.
- No custom Uvicorn start command is being used. Community Cloud should launch the selected Streamlit main file.

If the deployment is actually running on a different hosting service, set its project/root directory to the directory containing `app.py` and `backend/`, and use that service's Streamlit start command rather than `uvicorn backend.main:app`. The exact command syntax depends on that host.

## Runtime architecture

- The frontend validates simulation and comparison inputs with the shared Pydantic request models.
- It calls `backend.math_engine.simulate` for each requested simulation.
- The FastAPI application remains available for local development and API testing. Run it from the project root with:

  ```powershell
  uvicorn backend.main:app --reload
  ```

  Its interactive API documentation is available at `http://127.0.0.1:8000/docs`.

The Community Cloud frontend does not start or expose this local FastAPI server. If a separate remote API is introduced later, it will need its own deployment and an explicit, securely configured integration.
