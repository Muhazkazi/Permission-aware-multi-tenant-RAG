FROM clamav/clamav:1.4
RUN mkdir /run/scanner && chown 100:101 /run/scanner && chmod 700 /run/scanner
COPY clamd.conf /etc/clamav/clamd.conf
USER 100:101
ENTRYPOINT ["clamd", "--foreground=true"]
HEALTHCHECK --start-period=90s --interval=15s --timeout=5s CMD clamdscan --ping 1 || exit 1
