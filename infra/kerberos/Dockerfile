FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        krb5-kdc \
        krb5-admin-server \
        krb5-user \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY krb5.conf /etc/krb5.conf
COPY kdc.conf /etc/krb5kdc/kdc.conf
COPY kadm5.acl /etc/krb5kdc/kadm5.acl

COPY scripts/init-kdc.sh /usr/local/bin/init-kdc.sh

RUN sed -i 's/\r$//' /usr/local/bin/init-kdc.sh \
    && chmod +x /usr/local/bin/init-kdc.sh

EXPOSE 88/tcp 88/udp

ENTRYPOINT ["/usr/local/bin/init-kdc.sh"]