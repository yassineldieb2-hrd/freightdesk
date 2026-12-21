# FreightDesk frontend

React 19 + TypeScript + Vite dispatcher UI for FreightDesk. See the [main README](../README.md).

```powershell
npm install
npm run dev      # http://localhost:5173, proxies /api to the FastAPI backend on :8800
npm run build    # type-check and production build
```

The proxy reads `API_KEY` from the repository's root `.env` and adds the `X-API-Key` header on the server side,
so the key is never shipped to the browser.
