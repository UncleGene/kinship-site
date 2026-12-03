# Publish your family history site on Cloudflare

Cloudflare Workers serves the site at an address you choose, such as `family.example.org`. Cloudflare Access protects the family area. Relatives sign in with a one-time code sent to their email address.

## 1. Get ready

- Have a Cloudflare account with Zero Trust enabled and a domain whose DNS is managed by Cloudflare.
- Pick a hostname for the site, such as `family.example.org`.
- Build the site and run the release checks with `--strict`. Follow the [README walkthrough](../README.md#check-and-publish-your-site) if you need the commands.

## 2. Set up the family login

1. In the Cloudflare dashboard, go to **Zero Trust → Integrations → Identity providers**. If **One-time PIN** is missing, select **Add new identity provider** and add it. [Cloudflare’s email-code setup guide](https://developers.cloudflare.com/cloudflare-one/integrations/identity-providers/one-time-pin/)
2. Go to **Zero Trust → Access controls → Applications**. Choose **Create new application → Self-hosted and private**. Use **Add public hostname** to add two entries for the same site, one with the path `/family` and one with `/family/*`. The first covers the address without a trailing slash. The second covers the pages and files inside the family area. Select **One-time PIN** as a login method for the application. [Cloudflare’s Access setup guide](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)
3. Add an **Allow** policy. Under **Include → Emails**, enter your own email address. Use individual addresses for everyone you invite. The deploy command rejects group rules, domain-wide email rules, and **Everyone** rules that apply to the family area.

Check other Access applications that match the site, including applications for the whole hostname or wildcard hostnames. The deploy command rejects overlapping rules that could open the family area, such as **Bypass** rules. If you also restrict the public part of the site, use individual email addresses in that policy too. Edit the policies in the dashboard. The deploy command reads the policies to check them.

## 3. Configure the deploy command

Create a Cloudflare API token scoped to your account. Give it **Access: Apps and Policies — Read** and **Workers Scripts — Edit**. For a dry run alone, use **Workers Scripts — Read** instead.

For publishing and live checks, also grant **Zone → Workers Routes → Write** for the zone that contains your site’s hostname. Cloudflare requires this permission to connect the custom domain or remove it if the family area is exposed. [Cloudflare’s Workers permissions guide](https://developers.cloudflare.com/workers/authorization/workers/#routes-and-custom-domains)

Set these environment variables in the terminal session where you’ll run `kinship deploy`. Keep the token out of repository files.

| Variable | What to enter |
|---|---|
| `CLOUDFLARE_API_TOKEN` | Your API token |
| `CLOUDFLARE_ACCOUNT_ID` | Your Cloudflare account ID (32 hexadecimal characters) |
| `KINSHIP_HOSTNAME` | The address you chose, such as `family.example.org` |
| `KINSHIP_WORKER` | A name for the Worker, such as `family-site`. Use lowercase letters, digits, and hyphens. |

## 4. Run a dry run

Run the dry run from the folder containing `dist/`.

```sh
kinship deploy dist --dry-run
```

The dry run checks that the build lists every family file as protected, that Access covers both family paths, and that any existing Worker has its `workers.dev` and preview addresses disabled. It uploads nothing. On a first deploy, a note that the Worker does not exist yet is expected.

Continue when you see `ok: … would be deployed`. If you see `refused:`, follow the reason on that line. Fix the build or the Cloudflare settings it points to, then run the dry run again.

## 5. Publish and check the live site

```sh
kinship deploy dist
```

The command checks the build and Cloudflare settings before uploading. It also rejects other custom domains or routes that serve the Worker. It prints progress as it uploads the files, rechecks protection, and connects the site to your chosen hostname. After that, it requests family URLs without signing in to verify that Cloudflare prompts for sign-in or denies access.

| What you see | Exit code | What to do |
|---|---|---|
| `ok: … need a login` | 0 | Open the site and sign in with your email address. |
| `not verified yet` | 3 | The hostname is still connected. Wait a few minutes for DNS and the certificate, then run `kinship deploy dist --check-live`. |
| `UNPROTECTED: …` followed by `domain … detached` | 1 | A family URL was accessible without a login. The command disconnected the hostname. Fix Access, run the dry run, then deploy again. |
| `DOMAIN STILL ATTACHED` | 2 | A family URL is accessible without a login. Remove the Worker’s custom domain in the Cloudflare dashboard immediately. |
| `deploy refused` | 1 | The pre-upload checks failed. Fix the problems listed on the `refused:` lines. |
| `error: live check failed` | 1 | The hostname is connected and protection is unverified. Run `kinship deploy dist --check-live` now. Remove the custom domain in the dashboard if the check reports a problem or keeps failing. |
| Any other `error` | 1 | Check the stage where the command stopped. If it stopped while connecting the hostname, check the Worker’s custom domains in the dashboard and run the live check. |

You can repeat the live check any time with `kinship deploy dist --check-live`. When it passes, [invite your relatives](inviting.md).

## Publish an update

Build the site again, run the release checks with `--strict`, then run `kinship deploy dist`. Keep the bundle and build private between updates. The build includes the family pages and files, and the local preview opens them without a login.
