<!-- TEAMOS: begin (how to set up TeamOS from this repository, first on the page GitHub shows) -->

# Getting started with TeamOS

Run every command from the repository root.

## 1. Set the three values in the env file

In `teamos/deploy/plane.env` you set three values yourself:

- `SECRET_KEY` and `LIVE_SERVER_SECRET_KEY`: run this once for each key and paste in what it prints:

  ```bash
  openssl rand -hex 32
  ```

- `TEAMOS_ADMIN_EMAIL` and `TEAMOS_ADMIN_PASSWORD`: the super admin's address and first password (the service provider's instance admin). The api makes this account when it starts. The password must be strong; change it in the app after you sign in, then clear it here. `TEAMOS_ADMIN_FIRST_NAME` and `TEAMOS_ADMIN_LAST_NAME` are optional.

Never paste the keys into a commit, an issue or a chat.

### The mail settings

Invitations and sign-in codes are sent by email, so the server must know how to send mail. Set these in `teamos/deploy/plane.env` before you start the containers:

```
EMAIL_HOST=smtp.gmail.com
EMAIL_HOST_USER=you@example.com
EMAIL_HOST_PASSWORD=
EMAIL_PORT=587
EMAIL_USE_TLS=1
EMAIL_USE_SSL=0
EMAIL_FROM=you@example.com
```

- `EMAIL_HOST` and `EMAIL_PORT`: your SMTP server. For Gmail, use `smtp.gmail.com` on port 587.
- `EMAIL_HOST_USER`: the account that signs in to the SMTP server.
- `EMAIL_HOST_PASSWORD`: that account's SMTP password. For Gmail, use an app password (Google Account › Security › App passwords), not your normal password. Never commit it, since it stays only in `plane.env`, which git ignores.
- `EMAIL_USE_TLS=1` with `EMAIL_USE_SSL=0`: STARTTLS on port 587. For port 465, swap them (`EMAIL_USE_TLS=0`, `EMAIL_USE_SSL=1`).
- `EMAIL_FROM`: the sender address on the emails. With Gmail, use the same address as `EMAIL_HOST_USER`.

Without these, no invitation or sign-in code can be sent.

## 2. Build the images

```bash
teamos/deploy/build-images.sh
```

This builds `web`, `admin` and `backend`, tagged `dev`. Docker must be running. The first build takes several minutes. After a code change, you can rebuild one image only, for example `teamos/deploy/build-images.sh dev backend`.

## 3. Start the containers

```bash
docker compose -f deployments/cli/community/docker-compose.yml \
     -f teamos/deploy/docker-compose.teamos.yml --env-file teamos/deploy/plane.env up -d
```

Check that they are up:

```bash
docker compose -f deployments/cli/community/docker-compose.yml \
     -f teamos/deploy/docker-compose.teamos.yml --env-file teamos/deploy/plane.env ps
```

`migrator` runs Plane's migrations and ours, then exits: that is expected. If the stack was already running, `up -d` recreates the containers with the new values. A new `SECRET_KEY` signs everyone out.

## 4. Sign in to God mode as the super admin

The api made the super admin from `TEAMOS_ADMIN_EMAIL` and `TEAMOS_ADMIN_PASSWORD` when it started, so there is no setup form. Open http://localhost/god-mode/ and sign in with that address and password. If the sign-in page does not show, the api's log says why no super admin was made (a setting missing, or a password too weak): fix `plane.env` and run `up -d` again.

## 5. Set up email (SMTP)

In God mode, click **Email** in the sidebar and enter your SMTP server's details. Do this before anything else: people sign in to the web app with a code sent by email, so until email works nobody can sign in there.

## 6. Create the workspace (the company)

In God mode, click **Workspaces** in the sidebar, then **Create workspace**. One workspace is one company. Workspaces can be created only here, never from the web app.

## 7. Sign in to the web app

Open http://localhost and sign in as the super admin (`TEAMOS_ADMIN_EMAIL`), with the password or with a code emailed to that address.

The company is ready. Invite its people from the workspace (Settings › Members). To give the company its own super user, invite them as Admin and tick **Super user (instance admin)**: when they accept, they become an instance admin too. Only the super admin sees that tick. Then set up the structure in the TeamOS pages.

<!-- TEAMOS: end -->

<br /><br />

<p align="center">
<a href="https://plane.so">
  <img src="https://media.docs.plane.so/logo/plane_github_readme.png" alt="Plane Logo" width="400">
</a>
</p>
<p align="center"><b>Modern project management for all teams</b></p>

<p align="center">
    <a href="https://plane.so/"><b>Website</b></a> •
    <a href="https://forum.plane.so"><b>Forum</b></a> •
    <a href="https://x.com/planepowers"><b>X</b></a> •
    <a href="https://docs.plane.so/"><b>Documentation</b></a>
</p>

<p>
    <a href="https://app.plane.so/#gh-light-mode-only" target="_blank">
      <img
        src="https://media.docs.plane.so/GitHub-readme/github-top.webp"
        alt="Plane Screens"
        width="100%"
      />
    </a>
</p>

Meet [Plane](https://plane.so/), an open-source project management tool to track issues, run ~sprints~ cycles, and manage product roadmaps without the chaos of managing the tool itself. 🧘‍♀️

> Plane is evolving every day. Your suggestions, ideas, and reported bugs help us immensely. Do not hesitate to join in the conversation on [Forum](https://forum.plane.so) or raise a GitHub issue. We read everything and respond to most.

## 🚀 Installation

Getting started with Plane is simple. Choose the setup that works best for you:

- **Plane Cloud**
  Sign up for a free account on [Plane Cloud](https://app.plane.so)—it's the fastest way to get up and running without worrying about infrastructure.

- **Self-host Plane**
  Prefer full control over your data and infrastructure? Install and run Plane on your own servers. Follow our detailed [deployment guides](https://developers.plane.so/self-hosting/overview) to get started.

| Installation methods | Docs link                                                                                                                                                                               |
| -------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Docker               | [![Docker](https://img.shields.io/badge/docker-%230db7ed.svg?style=for-the-badge&logo=docker&logoColor=white)](https://developers.plane.so/self-hosting/methods/docker-compose)         |
| Kubernetes           | [![Kubernetes](https://img.shields.io/badge/kubernetes-%23326ce5.svg?style=for-the-badge&logo=kubernetes&logoColor=white)](https://developers.plane.so/self-hosting/methods/kubernetes) |
| All-in-one Docker    | [deployments/aio/community](./deployments/aio/community/README.md) · [docs](https://developers.plane.so/self-hosting/methods/docker-aio)                                                |

`Instance admins` can configure instance settings with [God mode](https://developers.plane.so/self-hosting/govern/instance-admin).

## 🌟 Features

- **Work Items**
  Efficiently create and manage tasks with a robust rich text editor that supports file uploads. Enhance organization and tracking by adding sub-properties and referencing related issues.

- **Cycles**
  Maintain your team’s momentum with Cycles. Track progress effortlessly using burn-down charts and other insightful tools.

- **Modules**
  Simplify complex projects by dividing them into smaller, manageable modules.

- **Views**
  Customize your workflow by creating filters to display only the most relevant issues. Save and share these views with ease.

- **Pages**
  Capture and organize ideas using Plane Pages, complete with AI capabilities and a rich text editor. Format text, insert images, add hyperlinks, or convert your notes into actionable items.

- **Analytics**
  Access real-time insights across all your Plane data. Visualize trends, remove blockers, and keep your projects moving forward.

## 🛠️ Local development

See [CONTRIBUTING](./CONTRIBUTING.md)

## ⚙️ Built with

[![React Router](https://img.shields.io/badge/-React%20Router-CA4245?logo=react-router&style=for-the-badge&logoColor=white)](https://reactrouter.com/)
[![Django](https://img.shields.io/badge/Django-092E20?style=for-the-badge&logo=django&logoColor=green)](https://www.djangoproject.com/)
[![Node JS](https://img.shields.io/badge/node.js-339933?style=for-the-badge&logo=Node.js&logoColor=white)](https://nodejs.org/en)

## 📸 Screenshots

  <p>
    <a href="https://plane.so" target="_blank">
      <img
        src="https://media.docs.plane.so/GitHub-readme/github-work-items.webp"
        alt="Plane Views"
        width="100%"
      />
    </a>
  </p>
  <p>
    <a href="https://plane.so" target="_blank">
      <img
        src="https://media.docs.plane.so/GitHub-readme/github-cycles.webp"
        width="100%"
      />
    </a>
  </p>
  <p>
    <a href="https://plane.so" target="_blank">
      <img
        src="https://media.docs.plane.so/GitHub-readme/github-modules.webp"
        alt="Plane Cycles and Modules"
        width="100%"
      />
    </a>
  </p>
  <p>
    <a href="https://plane.so" target="_blank">
      <img
        src="https://media.docs.plane.so/GitHub-readme/github-views.webp"
        alt="Plane Analytics"
        width="100%"
      />
    </a>
  </p>
   <p>
    <a href="https://plane.so" target="_blank">
      <img
        src="https://media.docs.plane.so/GitHub-readme/github-analytics.webp"
        alt="Plane Pages"
        width="100%"
      />
    </a>
  </p>
</p>

## 📝 Documentation

Explore Plane's [product documentation](https://docs.plane.so/) and [developer documentation](https://developers.plane.so/) to learn about features, setup, and usage.

## ❤️ Community

Join the Plane community on our [Forum](https://forum.plane.so), and use [GitHub issues](https://github.com/makeplane/plane/issues) for bug reports and feature requests. We follow a [Code of conduct](./CODE_OF_CONDUCT.md) in all our community channels.

Feel free to ask questions, report bugs, participate in discussions, share ideas, request features, or showcase your projects. We’d love to hear from you!

## 🛡️ Security

If you discover a security vulnerability in Plane, please report it responsibly instead of opening a public issue. We take all legitimate reports seriously and will investigate them promptly. See [Security policy](./SECURITY.md) for more info.

To disclose any security issues, please [report them privately on GitHub](https://github.com/makeplane/plane/security/advisories/new) or email us at security@plane.so.

## 🤝 Contributing

There are many ways you can contribute to Plane:

- Report [bugs](https://github.com/makeplane/plane/issues/new?template=--bug-report.yaml) or submit [feature requests](https://github.com/makeplane/plane/issues/new?template=--feature-request.yaml).
- Review the [documentation](https://docs.plane.so/) and tell us on the [Forum](https://forum.plane.so) or in a GitHub issue where it is wrong or incomplete.
- Add or update [translations](./CONTRIBUTING.md#contributing-to-language-support).
- Talk or write about Plane or any other ecosystem integration and [let us know](https://forum.plane.so)!
- Show your support by upvoting [popular feature requests](https://github.com/makeplane/plane/issues).

Please read [CONTRIBUTING.md](./CONTRIBUTING.md) for details on the process for submitting pull requests to us.

### Repo activity

![Plane Repo Activity](https://repobeats.axiom.co/api/embed/2523c6ed2f77c082b7908c33e2ab208981d76c39.svg "Repobeats analytics image")

### We couldn't have done this without you.

<a href="https://github.com/makeplane/plane/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=makeplane/plane" />
</a>

## License

This project is licensed under the [GNU Affero General Public License v3.0](./LICENSE.txt).
