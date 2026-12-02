# cbw-queue

Small Python demo: poll an Azure Storage queue, print each message, delete it.
`--publish` sends each stdin line as a message instead.

## Run

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
az login

export AZURE_STORAGE_ACCOUNT=<storage-account>
.venv/bin/python subscriber.py
```

Or skip the RBAC setup with a connection string:

```sh
export AZURE_STORAGE_CONNECTION_STRING=$(az storage account show-connection-string -n <storage-account> -g <resource-group> --query connectionString -o tsv)
```

Publish:

```sh
printf 'one\ntwo\n' | .venv/bin/python subscriber.py --publish
```

## Notes

- `az login` auth needs the **Storage Queue Data Contributor** role on the account.
  `Contributor` on the subscription is not enough to assign it.
- Colors auto-disable when output is not a TTY; `NO_COLOR` / `FORCE_COLOR` override.
- Tests: `.venv/bin/python -m pytest tests/ -q`
