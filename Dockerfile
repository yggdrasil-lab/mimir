FROM node:22-slim

WORKDIR /usr/src/app

# Verify Node >= 22.22 as required by Quartz v5.6.0
RUN node -e 'const [maj, min] = process.versions.node.split(".").map(Number); if (maj < 22 || (maj === 22 && min < 22)) { console.error("Node >= 22.22 required, got " + process.versions.node); process.exit(1); }'

# Install system dependencies (git and ca-certificates are required by quartz and plugins)
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/* \
    && git config --global --add safe.directory "*"

# Clone Quartz v5.6.0 engine
RUN git clone --depth 1 --branch v5.6.0 https://github.com/jackyzha0/quartz.git .

# Install dependencies and bundled @quartz-community plugins
RUN npm install && npx quartz plugin install

# Writable content root so entrypoint.sh can symlink index.md while subdirs mount :ro
RUN mkdir -p /usr/src/app/content

# Copy Mimir Quartz 5 configs and entrypoint
COPY quartz.docs.yaml quartz.wiki.yaml entrypoint.sh ./
RUN chmod +x /usr/src/app/entrypoint.sh

EXPOSE 8080

ENTRYPOINT ["/usr/src/app/entrypoint.sh"]
