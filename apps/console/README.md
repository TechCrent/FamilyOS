# Console

The website for the person who manages the system: people, accounts, devices, shared records and operations. Built with
Next.js. Family members use the family app instead ([why](../../docs/architecture/surfaces.md)).

```bash
npm ci
npm run dev      # http://localhost:3000, with the backend running
npx tsc --noEmit
npm test
npm run build
```

Pages are in `src/app/command-centre/`, shared parts in `src/components/`, colours in `src/design/`.
