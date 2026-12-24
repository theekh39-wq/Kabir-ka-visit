# OB55 Info API

A small Flask/Vercel API that uses the OB55 profile-check request pattern to return only:

- uid
- nickname
- region
- level

## Endpoint

`GET /info?uid=781787421&region=IND`

It also accepts `UID` and `server_name` as aliases.

## Token configuration

For local/Vercel deployment, configure `OB55_TOKEN` as an environment variable, or place a private token file locally. Do not commit real tokens to GitHub.

## Health

`GET /health`
