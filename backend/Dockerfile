# Build the geometry checker and renderer separately. No compiler is needed at runtime.
FROM python:3.12-slim AS studwork-native
RUN apt-get update && apt-get install -y --no-install-recommends g++
WORKDIR /native
COPY pip_premium_chatgpt/engine/*.cpp ./
RUN for tool in contact raster crossing; do \
        g++ -std=c++17 -O3 -pthread -fPIC -shared "$tool.cpp" -o "$tool.so" || exit 1; \
    done

# Minimal Dockerfile for Railway deployment
FROM python:3.12-slim

# Install system dependencies for Open3D
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        libx11-6 \
        libseccomp2 \
        libgomp1 \
        xvfb \
        blender \
        leocad \
        libgl1-mesa-dri \
        curl \
        unzip \
        git \
        nodejs \
        && rm -rf /var/lib/apt/lists/* \
        && apt-get clean

# Install uv
RUN pip install --no-cache-dir uv

# Set working directory
WORKDIR /app

# Install the same LDraw library used by the local npm setup. The sandbox can read /opt/ldraw.
COPY src/utils/supplier_colors.py /tmp/src/utils/supplier_colors.py
COPY supplier_parts /tmp/supplier_parts
COPY setup_ldraw.py /tmp/brickbuilder-setup-ldraw.py
RUN python /tmp/brickbuilder-setup-ldraw.py /opt/ldraw && \
    ln -s /opt/ldraw /root/ldraw && \
    rm /tmp/brickbuilder-setup-ldraw.py

# Pip runs build scripts written by the model. They run as this account, which owns nothing,
# has no login and cannot read the API's environment. The shape cache is written by the API and
# only read by that account.
RUN useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin pip-sandbox && \
    mkdir -p /var/cache/brickbuilder-pip
ENV PIP_SANDBOX_USER=pip-sandbox
ENV PIP_AGENT_CACHE=/var/cache/brickbuilder-pip

# Copy project files (README.md is required for package build)
COPY . .
COPY --from=studwork-native /native/*.so /app/pip_premium_chatgpt/native/

# Install Python dependencies
RUN uv sync --frozen && uv run playwright install --with-deps --only-shell chromium

ENV LDRAW_DIR=/root/ldraw
# Reject a broken native build, old parts library or inaccessible script account before deployment.
RUN .venv/bin/python -B -c "from pip_premium_chatgpt.worker import preflight; preflight()"
ENV APPLE_ROOT_CERTIFICATES_DIR=/app/certificates/apple

# Note: Background removal now uses fal.ai BiRefNet v2 (GPU) instead of local rembg.
# rembg is kept as a fallback dependency but the u2net model is no longer pre-downloaded.

# Set environment variables for headless operation
ENV DISPLAY=:99
ENV PYTHONPATH=/app/src
ENV OPEN3D_HEADLESS=1
ENV PYOPENGL_PLATFORM=egl
ENV PATH="/app/.venv/bin:$PATH"

# Expose port
EXPOSE $PORT

# Make start script executable and use it
RUN chmod +x start.sh
CMD ["./start.sh"]
