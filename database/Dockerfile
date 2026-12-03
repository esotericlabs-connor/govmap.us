# Both deployment variants and CI use this patched PostgreSQL 16 base.
FROM postgres:16-alpine@sha256:f2f98726820d0342055351c6e9d36e705f5bfffb3dd53ff556325114b08afb6d AS postgres-base

# Floors cover fixed CVEs in the pinned base; drop each once a base digest
# bump ships at least that version.
RUN apk add --no-cache \
        'zlib>=1.4-r0' 'libxslt>=1.1.43-r4' 'krb5-libs>=1.22.3-r0' \
        'libcrypto3>=3.5.9-r1' 'libssl3>=3.5.9-r1' 'libxml2>=2.13.9-r5' \
        'busybox>=1.37.0-r32' 'busybox-binsh>=1.37.0-r32' 'ssl_client>=1.37.0-r32'

FROM postgres-base

# Alpine's pgbackrest package depends on the generic `postgresql` provider,
# which apk would satisfy with a second, newer PostgreSQL server beside the
# official 16 build. The empty virtual package satisfies that dependency
# instead (apk's "creating empty virtual package" warning is expected).
RUN apk add --no-cache --virtual postgresql=16.0 \
    && apk add --no-cache pgbackrest

# Baked in rather than bind-mounted: Coolify resolves relative bind sources on
# the host, where repository files don't exist, so a file mount becomes an
# empty directory and the container fails to start. Must stay identical to
# backup/pgbackrest.conf (a unit test enforces it).
COPY pgbackrest.conf /etc/pgbackrest/pgbackrest.conf
COPY entrypoint.sh /usr/local/bin/govmap-postgres-entrypoint
RUN chmod 755 /usr/local/bin/govmap-postgres-entrypoint

ENTRYPOINT ["/usr/local/bin/govmap-postgres-entrypoint"]
CMD ["postgres"]
