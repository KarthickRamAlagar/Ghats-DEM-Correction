# client

React 18 + Vite + Tailwind front end of the Tamil Nadu Maths DEM correction app.

    cd client
    cp .env.example .env      # fill the optional keys
    npm install
    npm run dev               # http://localhost:5173  (needs the server on :8000 for live pages)

Pages: Dashboard (spatial explorer), New Inputs, Elevation Correction, Model evaluation (Maths engine + Maths versus ML), Datasets, EDA, Ask Your Data, SDG, Ops, Settings.
The Maths-versus-ML comparison lives only inside the Evaluation page.
