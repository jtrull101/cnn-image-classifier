# Architecture Documentation

## Overview
This document describes the rearchitected codebase for the Alzheimer's MRI Neural Network project.

## Architectural Principles

The rearchitected codebase follows these key principles:

1. **Separation of Concerns**: Each module has a single, well-defined responsibility
2. **Abstraction**: Base classes define interfaces that can be extended
3. **Configurability**: Configuration is centralized and type-safe using dataclasses
4. **Testability**: Components are designed to be easily tested in isolation
5. **Reusability**: Common functionality is extracted into utility modules

## Module Structure

```
src/img_classifier_cnn/
├── config/              # Configuration management
│   ├── __init__.py
│   ├── base_config.py   # Base configuration class
│   └── alzheimer_config.py  # Alzheimer-specific configuration
├── data/                # Data loading and preprocessing
│   ├── __init__.py
│   ├── base_loader.py   # Abstract data loader interface
│   └── image_loader.py  # Image data loader implementation
├── models/              # Model architectures
│   ├── __init__.py
│   ├── base_model.py    # Abstract model interface
│   └── cnn_classifier.py  # CNN model implementations
├── training/            # Training pipeline
│   ├── __init__.py
│   ├── callbacks.py     # Custom training callbacks
│   └── trainer.py       # Training orchestration
└── utils/               # Utility functions
    ├── __init__.py
    └── file_utils.py    # File operations utilities
```

## Component Details

### Configuration Module (`config/`)

**Purpose**: Centralize all configuration parameters for the project.

**Components**:
- `BaseConfig`: Base configuration class with common parameters
- `AlzheimerConfig`: Alzheimer-specific configuration extending BaseConfig

**Key Features**:
- Type-safe configuration using Python dataclasses
- Automatic path initialization
- Derived properties for common paths (models_dir, logs_dir, cache_dir)
- Easy to extend for new datasets or model architectures

**Usage Example**:
```python
from src.img_classifier_cnn.config import AlzheimerConfig

config = AlzheimerConfig(batch_size=32, num_epochs=25, learning_rate=0.001)
config.create_directories()
```

### Data Module (`data/`)

**Purpose**: Handle all data loading, preprocessing, and caching.

**Components**:
- `BaseDataLoader`: Abstract base class defining the data loader interface
- `ImageDataLoader`: Concrete implementation for image datasets

**Key Features**:
- Abstract interface allows easy swapping of data sources
- Automatic dataset download from Google Drive
- Data caching for faster subsequent loads
- Configurable data splitting and reduction
- Support for multiple image formats

**Usage Example**:
```python
from src.img_classifier_cnn.data import ImageDataLoader
from src.img_classifier_cnn.config import AlzheimerConfig

config = AlzheimerConfig()
loader = ImageDataLoader(config)

# Setup and load data
loader.setup()
X_train, y_train = loader.load_train_data()
X_test, y_test = loader.load_test_data()
```

### Models Module (`models/`)

**Purpose**: Define and manage model architectures.

**Components**:
- `BaseModel`: Abstract base class for all models
- `CNNClassifier`: Convolutional neural network implementation
- `SimpleCNN`: Lighter CNN for quick experiments
- `sizing.py`: fits the batch size and an `auto` architecture into the free memory (ADR 21)
- `hardware.py`: reads free GPU memory (NVML) or free RAM

**Key Features**:
- Consistent interface for all models
- Easy model compilation and training
- Model persistence (save/load)
- Reproducible results via seed management

**Usage Example**:
```python
from src.img_classifier_cnn.models import CNNClassifier
from src.img_classifier_cnn.config import AlzheimerConfig

config = AlzheimerConfig()
model = CNNClassifier(config)
model.compile()
model.summary()
```

### Training Module (`training/`)

**Purpose**: Orchestrate the training process.

**Components**:
- `Trainer`: Main training pipeline orchestrator
- `AccuracyThresholdCallback`: Custom callback to stop training at target accuracy

**Key Features**:
- Complete training pipeline management
- Automatic data preparation and splitting
- Configurable callbacks (early stopping, checkpointing)
- Training history visualization
- Automatic results logging

**Usage Example**:
```python
from src.img_classifier_cnn.training import Trainer
from src.img_classifier_cnn.models import CNNClassifier
from src.img_classifier_cnn.data import ImageDataLoader
from src.img_classifier_cnn.config import AlzheimerConfig

config = AlzheimerConfig()
model = CNNClassifier(config)
data_loader = ImageDataLoader(config)

trainer = Trainer(config, model, data_loader)
acc, loss = trainer.run(plot=True, force_save=False)
```

### Utils Module (`utils/`)

**Purpose**: Provide common utility functions.

**Components**:
- `file_utils.py`: File and directory operations

**Key Features**:
- Google Drive download functionality
- Archive extraction (zip and other formats)
- Directory management
- Dataset organization

## Design Patterns Used

### 1. Abstract Base Class (ABC) Pattern
- `BaseModel`, `BaseDataLoader`, `BaseConfig`
- Ensures consistent interfaces across implementations
- Makes it easy to add new model types or data sources

### 2. Strategy Pattern
- Different data loaders can be swapped without changing training code
- Different models can be used with the same training pipeline

### 3. Template Method Pattern
- `Trainer` defines the training workflow
- Specific steps can be customized via configuration

### 4. Factory Pattern (Implicit)
- Configuration classes act as factories for creating properly configured objects
- Ensures all components use consistent settings

## Benefits of the New Architecture

### 1. Maintainability
- Clear module boundaries
- Single responsibility principle
- Easy to locate and fix bugs

### 2. Extensibility
- Add new models by extending `BaseModel`
- Add new data sources by extending `BaseDataLoader`
- Add new configurations by extending `BaseConfig`

### 3. Testability
- Each component can be tested in isolation
- Mock objects can easily replace real implementations
- Test coverage is comprehensive (73 tests)

### 4. Reusability
- Components can be reused across different projects
- Configuration system is generic and adaptable
- Data loading pipeline works for any image classification task

### 5. Type Safety
- Python type hints throughout
- Dataclasses provide runtime type checking
- Reduces runtime errors

## Migration Guide

### From Old Code to New Architecture

**Old Way** (monolithic):
```python
# Everything in one place
init()
load_data()
train_model(epochs=25)
```

**New Way** (modular):
```python
from src.img_classifier_cnn.config import AlzheimerConfig
from src.img_classifier_cnn.data import ImageDataLoader
from src.img_classifier_cnn.models import CNNClassifier
from src.img_classifier_cnn.training import Trainer

# Configure
config = AlzheimerConfig(num_epochs=25)

# Load data
data_loader = ImageDataLoader(config)
data_loader.setup()

# Create model
model = CNNClassifier(config)

# Train
trainer = Trainer(config, model, data_loader)
acc, loss = trainer.run()
```

## Future Enhancements

1. **Add More Data Loaders**: Support for medical imaging formats (DICOM, NIfTI)
2. **Add More Models**: Transfer learning models (ResNet, VGG, EfficientNet)
3. **Add Data Augmentation**: Built-in augmentation pipeline
4. **Add Experiment Tracking**: Integration with MLflow or Weights & Biases
5. **Add Model Interpretability**: Grad-CAM and attention visualizations
6. **Add Distributed Training**: Multi-GPU and multi-node support

## Container hardening

The compose services run with a read-only root filesystem, all capabilities dropped,
`no-new-privileges`, and memory and process limits.

| Service | Writable | Extra capabilities | Memory |
|---|---|---|---|
| `api` | volumes `api-data` (database) and `api-share` (models, datasets, training output), `/tmp` | none | 4 GB |
| `nginx` | in-memory `/etc/nginx/conf.d`, `/var/cache/nginx`, `/var/run`, `/tmp` | `CHOWN`, `DAC_READ_SEARCH`, `NET_BIND_SERVICE`, `SETGID`, `SETUID` | 256 MB |
| `oauth2-proxy` | nothing | none | 256 MB |

nginx's entrypoint starts as root to bind ports 80 and 443 and change user, and reads the private
key through `DAC_READ_SEARCH`, so the key can stay mode 600. Data that earlier versions kept inside
the API container is now on the volumes; it was lost whenever the container was recreated.

## Dependency licences

`make licenses` (part of `make security`, so the Security Scan job) fails when a locked dependency's
licence is not on the allowlist in `scripts/check_licences.py`: MIT, BSD, Apache-2.0, ISC, MPL-2.0,
PSF, Zlib, Unlicense and similar. Licences come from PyPI's metadata for each pinned version.
Dual-licensed packages pass if any option is allowed.

A package that cannot pass is named in `ALLOWED_BY_NAME` with the reason someone reviewed it:
NVIDIA's CUDA runtime (see [ADR 12](adr/0012-ship-only-the-cuda-files-nvidia-lists-and-train-without-xla.md)),
`text-unidecode` (Artistic or GPL, tests only), `namex` and `wrapt` (empty or prose metadata). A named
package that starts passing on its own fails the check, so the list only shrinks.

## HealthScanAI gRPC trial

[ADR 23](adr/0023-trial-grpc-in-the-api-process.md) describes the optional listener.
The job RPCs read the same in-process state as HTTP. `GetDownloadStatus` and
`GetTrainingStatus` return the current snapshot. `WatchDownload` and `WatchTraining`
start with that snapshot and close after a terminal event. Training cancellation
is terminal. Unreported scores remain absent even when other metrics are zero.

The classifier validates the bearer token when a watch opens. Expiry alone
does not close an established watch. Set a bounded stream deadline to limit
how long the subscription can remain active. Each reconnect requires a valid
token. An expired token returns `UNAUTHENTICATED` before the first snapshot.
After renewal, reopen the watch by job ID to read the current state.

`ListModels`, `ListDatasets` and `ListTrainingJobs` accept an optional limit (1 to
1,000) and the same opaque cursor as their HTTP counterparts. The default page
holds 100 models or datasets, or 50 training jobs. Pass `next_cursor` back as
`cursor` until it is absent. The total covers the entire collection. Dataset
lookups by name must follow pages until the name is found or the list ends.

`DiscoverModels` scans the configured directories for the same model files as HTTP.
`LoadModel`, `ActivateModel` and `UnloadModel` require the creator role. Both
transports use the same directory checks and active model. Unloading a model
removes its registry entry and leaves its file on disk.

`ComparePredictions` accepts image bytes, a filename and model names. Omit the names
to compare all loaded models. Both transports classify a repeated name once,
in first-selection order. The response maps each name to its scores. A model
that fails returns `ERROR`, zero confidence and no probabilities. An empty registry
with no names returns `INVALID_ARGUMENT`. The image upload limit applies, with up
to 8,192 additional bytes for the remaining protobuf fields and framing. Both
`Predict` and `ComparePredictions` leave prediction history unchanged.

Set `IMG_CLASSIFIER_MAX_UPLOAD_BYTES` in the Compose environment to limit each
encoded image on both listeners. Blank uses the 10 MiB default. The gRPC
listener accepts one image per unary request up to that limit. Larger images
are rejected. The separate nginx `IMG_CLASSIFIER_MAX_BODY_SIZE` ceiling
applies to the entire HTTP request, including multipart overhead.

`GetDatasetInfo` accepts a listed path or relative dataset name and returns the
class distribution, sample dimensions and recommended complexity. Missing sample
dimensions use an empty list. `DeleteDataset` requires a direct directory name.
Both calls require the creator role. Deleting an alias or nested path is rejected
before removal on both transports.

`StartDownload` requires the creator role. Supply an HTTPS URL and optionally a
name, extraction preference, origin credential and idempotency key. Extraction
defaults to enabled. The origin credential is separate from the RPC bearer token.
A retry with the same key returns the original queued receipt with `replayed` set.
HTTP makes the receipt available after its final successful send, even while
the background job is running. An incomplete response releases the key.
The HTTP and RPC listeners share a key store for 24 hours. HTTP request bytes must
match the compact JSON encoding of supplied fields in schema order for replay
across transports. A different body returns `ALREADY_EXISTS` and an outstanding
reservation returns `ABORTED`. Follow the returned job through `WatchDownload`.

`StartTraining` uses the same key rules as `StartDownload`. Omitted options take
the HTTP defaults. Supply a confined dataset path and a filename-safe project
name. Subscribe to `WatchTraining` using the returned job ID. `CancelTraining`
publishes a terminal cancellation to active subscribers and removes the job
from the registry. A running TensorFlow thread can still finish its work. Both
training commands require the creator role.

The default deployment remains HTTP only. To enable the trial on an internal Compose
network, add `docker-compose.grpc.yml` to the existing Compose files. Set
`IMG_CLASSIFIER_GRPC_TLS_DIR` to a private host directory outside the checkout.
It must contain a PEM server chain named `server.crt`, its private key `server.key`
and a dedicated client signing CA bundle `client-ca.crt`. Give UID 10001 read access.
Keep the client key and CA signing key off the server. Issue a server certificate
valid for the DNS name used by the client. Restart the service after rotation.

Compose clients use `api:50051`. The overlay publishes no host port. Outside Compose,
set both `IMG_CLASSIFIER_GRPC_ADDRESS` and `IMG_CLASSIFIER_GRPC_TLS_DIR` in the API
process. Omit the address to disable the listener. A disabled HTTP authentication
setting is incompatible with enabling gRPC.

Each call requires a trusted client certificate, a deadline and an
`authorization` metadata value containing `Bearer` followed by a Keycloak access
token with the user or creator role. Pass W3C `traceparent` metadata for correlation.
Missing credentials return UNAUTHENTICATED, insufficient roles PERMISSION_DENIED,
bad images or missing deadlines INVALID_ARGUMENT, missing models or jobs NOT_FOUND
and oversized images RESOURCE_EXHAUSTED. TLS failures happen before RPC handling.

### Connect HealthScanAI and rehearse rollback

Keep HealthScanAI's `classifier.base-url`, Keycloak token endpoint and separate
user and creator clients configured. The base URL is required even during the
trial. Mount the client identity and server trust bundle read-only in the
backend. Keep both signing keys outside the application containers.

These Spring properties assume the backend can resolve the classifier as
`api` on a shared private network and the server certificate covers that name.
Use the actual private DNS name when the services run in separate stacks.
The one-hour subscription deadline matches the parity fixture.

```properties
classifier.transport=grpc
classifier.grpc.endpoint.host=api
classifier.grpc.endpoint.port=50051
classifier.grpc.endpoint.trust-bundle=/run/classifier-client/server-ca.crt
classifier.grpc.endpoint.certificate=/run/classifier-client/client.crt
classifier.grpc.endpoint.private-key=/run/classifier-client/client.key
classifier.grpc.stream-timeout=1h
```

The trust bundle verifies the classifier. The client chain must verify against
the server's `client-ca.crt`. Restart the backend after rotating client files.
A channel reconnect alone reuses credentials loaded at startup.

1. Pause new submissions and record active job IDs. Drain in-flight requests
   before restarting HealthScanAI with the selected transport.
2. Check authenticated classifier health through HealthScanAI and follow a
   known job through the browser relay. Backend liveness alone cannot verify
   the classifier connection. Check that the inactive listener saw no calls.
3. To roll back, restore access to the HTTP base URL, set
   `classifier.transport=http` and restart HealthScanAI. Verify authenticated
   health and job status over HTTP and progress over SSE before resuming work.
   Reconcile outstanding jobs by ID. Never resubmit a job to test rollback.

The selector covers all 17 unary operations and both streams. There is no
automatic fallback. HTTP remains the default until rollout is approved.

For gRPC comparisons, the serialized request has a 8,192-byte allowance
above the actual image length. This includes Protobuf tags and lengths,
the generated image name and every UTF-8 model name, including duplicates.
HealthScanAI limits comparisons to five names. That count alone cannot
guarantee the request fits. An oversized envelope returns
`RESOURCE_EXHAUSTED` even for a small image.

### Build and verify bindings

Edit `proto/classifier/v1/classifier.proto` and run `make grpc` on Linux amd64.
The Python wheel, source distribution and `classifier-v1-sources.jar` land in
`dist/`. Both Java generators read the schema from the source distribution.
The Python wheel compiles its bindings during the build. Run `make sync` after
schema changes. HealthScanAI generates its client during its own Gradle build.

`make grpc-check` compares the unpacked wheel and Java sources JAR with fresh
compiler output from the checkout. Commit the schema only. CI rejects tracked
Java bindings in `sdk/java` and generated Python modules and stubs in `proto/`.
It checks compatibility with the schema in `origin/main` when
present. Set `GRPC_BASE` to a different local Git revision to check another base.
Branch CI compares feature pushes against the default branch, default-branch
pushes against their previous revision and pull requests against their base.
The RPC package build exports hashed constraints from the locked grpc group.
CI sets `GRPC_DIST` to retain the checked wheel, source distribution and
Java sources JAR together in the build artifacts.
