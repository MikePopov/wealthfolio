# Hosted Promptfoo

The full viewer runs at https://evals.165.232.116.140.sslip.io on resta-bot.
Caddy provides HTTPS and Basic authentication. The username is evals.
The password is held in the local credentials file and GitHub Actions secret
PROMPTFOO_REPORT_PASSWORD. Never commit the generated Caddyfile or credentials.

The deployed project lives under /opt/wealthfolio-promptfoo. Promptfoo data and
Caddy certificates use separate Docker named volumes. Container restarts retain
the database. Removing volumes destroys saved history.

compose.yaml pins Promptfoo to the framework's version. Caddyfile.example needs
a bcrypt password hash before deployment. The two containers have memory and CPU
limits for the shared server. Promptfoo has no published host port; Caddy is the
external entry point on ports 80 and 443.

The report-publication workflow uploads saved JSON exports after completed live
eval runs. It also supports manual publication of earlier run artifacts.
Uploads use the existing Promptfoo API over HTTPS with Basic authentication.
The server does not receive model API keys.

This hostname uses sslip.io and depends on the Droplet IP. A custom domain can
replace it in Caddy and the publication workflow when available.
