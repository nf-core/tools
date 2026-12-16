# devcontainers/miniconda image based on debian (bookworm)
# see tags and images: https://mcr.microsoft.com/en-us/artifact/mar/devcontainers/miniconda/tags
FROM mcr.microsoft.com/devcontainers/miniconda@sha256:94664867d503ef3f18b317cea05090a26b6bac1a9adce64a2f9c89afcc960f97 AS build

# Replace the Anaconda defaults channels (which require accepting their Terms of Service)
# with conda-forge and bioconda. Uses --system because defaults is set in /opt/conda/.condarc
RUN conda config --system --remove channels defaults && \
    conda config --system --add channels bioconda && \
    conda config --system --add channels conda-forge && \
    conda config --system --set channel_priority strict

# Install python 3.14 (the image's Anaconda packages are built for 3.14), uv, nextflow and nf-test in one solve
RUN conda install -y python=3.14 uv nextflow nf-test && \
    conda clean -afy

# Install dependencies for apptainer build and apptainer and run apt clean
RUN rm -f /etc/apt/sources.list.d/yarn.list && \
    apt-get update --quiet && \
    apt-get install -y curl rpm2cpio cpio && \
    curl -s https://raw.githubusercontent.com/apptainer/apptainer/main/tools/install-unprivileged.sh | bash -s - /usr/local/apptainer && \
    echo "PATH=/usr/local/apptainer/bin:$PATH" >> $HOME/.bashrc && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

# copy this repo at current revision (after the slow installs, so source edits keep their cache)
COPY . /root/nfcore-tools/

# Install local nf-core tools version
RUN uv pip install --system --no-cache-dir /root/nfcore-tools/

# Final stage to copy only the required files after installation
FROM mcr.microsoft.com/devcontainers/base:2.2.7-debian12@sha256:06701e75787b0b948709e803f95b42cabf37607b1c308c57471d6f0252149d87 AS final
LABEL org.opencontainers.image.source="https://github.com/nf-core/tools"

# Copy only the conda environment and site-packages from build stage
COPY --from=build /opt/conda /opt/conda
COPY --from=build /root/nfcore-tools/nf_core /root/nfcore-tools/nf_core

# Copy aptainer install from build stage
COPY --from=build /usr/local/apptainer /usr/local/apptainer
COPY --from=build /root/.bashrc /root/.bashrc
