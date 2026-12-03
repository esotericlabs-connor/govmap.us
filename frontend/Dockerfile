# All stages pin the same base digest so a rebuild is reproducible and a
# re-pushed tag can't change what ships; Dependabot proposes digest bumps.
# --- deps: install node_modules ---
FROM node:24.23.0-bookworm-slim@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

# --- builder: compile the Next.js standalone bundle ---
FROM node:24.23.0-bookworm-slim@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f AS builder
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .

# NEXT_PUBLIC_* values are inlined into the client bundle at BUILD time, so
# they must be the real production URLs here, not injected at runtime.
ARG NEXT_PUBLIC_API_URL
ARG NEXT_PUBLIC_APP_URL
ARG NEXT_PUBLIC_MARKETING_URL
ARG NEXT_PUBLIC_TURNSTILE_SITE_KEY
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL \
    NEXT_PUBLIC_APP_URL=$NEXT_PUBLIC_APP_URL \
    NEXT_PUBLIC_MARKETING_URL=$NEXT_PUBLIC_MARKETING_URL \
    NEXT_PUBLIC_TURNSTILE_SITE_KEY=$NEXT_PUBLIC_TURNSTILE_SITE_KEY

RUN npm run build

# --- runner: minimal runtime image ---
FROM node:24.23.0-bookworm-slim@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f AS runner
WORKDIR /app
ARG SOURCE_COMMIT=unknown
ENV NODE_ENV=production \
    PORT=3000 \
    HOSTNAME=0.0.0.0 \
    APP_COMMIT_SHA=$SOURCE_COMMIT

RUN node -e "if (!/^(unknown|[a-f0-9]{40})$/.test(process.env.APP_COMMIT_SHA)) { throw new Error('SOURCE_COMMIT must be a full Git SHA or unknown'); }"

# Keep the slim base's security libraries current and fail if its mirrors do
# not yet provide the fixes required by the image scan.
RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade \
        zlib1g libzstd1 libpam-modules libpam-modules-bin libpam-runtime libpam0g \
    && zlib_version="$(dpkg-query -W -f='${Version}' zlib1g)" \
    && { dpkg --compare-versions "$zlib_version" ge '1:1.2.13.dfsg-1+deb12u1' \
         || { echo "zlib1g $zlib_version predates the CVE-2026-85091 fix" >&2; exit 1; }; } \
    && zstd_version="$(dpkg-query -W -f='${Version}' libzstd1)" \
    && { dpkg --compare-versions "$zstd_version" ge '1.5.4+dfsg2-5+deb12u1' \
         || { echo "libzstd1 $zstd_version predates the CVE-2026-124851 fix" >&2; exit 1; }; } \
    && for package in libpam-modules libpam-modules-bin libpam-runtime libpam0g; do \
        version="$(dpkg-query -W -f='${Version}' "$package")"; \
        dpkg --compare-versions "$version" ge '1.5.2-6+deb12u3' \
            || { echo "$package $version predates the CVE-2025-6020 fix" >&2; exit 1; }; \
    done \
    && rm -rf /var/lib/apt/lists/*

# The standalone server needs only `node`; drop the bundled package managers
# so they aren't shipped (or patched) in production.
RUN rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack /opt/yarn-v* \
    /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack /usr/local/bin/yarn /usr/local/bin/yarnpkg

COPY --from=builder /app/public ./public
COPY --from=builder /app/.next/standalone ./
COPY --from=builder /app/.next/static ./.next/static

USER node
EXPOSE 3000
CMD ["node", "server.js"]
