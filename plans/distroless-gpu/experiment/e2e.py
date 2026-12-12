"""Train with the project's Trainer on synthetic images, save, reload, predict; report device use."""

import os, sys, tempfile, time, json
from pathlib import Path
import numpy as np
import tensorflow as tf
from img_classifier_config import BaseConfig
from img_classifier_data.base_loader import BaseDataLoader
from img_classifier_models.cnn_classifier import CnnClassifier
from img_classifier_training.trainer import Trainer

SIZE, CLASSES = 128, 4


def make(n, rng):
    """Class k = a bright block in quadrant k, plus noise: easily separable."""
    y = rng.integers(0, CLASSES, n)
    x = rng.random((n, SIZE, SIZE, 3), dtype=np.float32) * 0.2
    h = SIZE // 2
    for i, k in enumerate(y):
        r, c = divmod(int(k), 2)
        x[i, r * h : (r + 1) * h, c * h : (c + 1) * h, :] += 0.8
    return x, y


class Loader(BaseDataLoader):
    def __init__(self, config, rng):
        super().__init__(config)
        self.rng = rng

    def load_train_data(self):
        return make(512, self.rng)

    def load_test_data(self):
        return make(256, self.rng)

    def download_dataset(self):
        return True

    def prepare_dataset(self):
        return True


work = Path(tempfile.mkdtemp(prefix="gpu-e2e-", dir=sys.argv[1]))
cfg = BaseConfig(
    working_dir=work,
    num_classes=CLASSES,
    num_epochs=4,
    batch_size=32,
    image_size=(SIZE, SIZE),
    min_accuracy_to_save=0.0,
)
rng = np.random.default_rng(0)
gpus = tf.config.list_physical_devices("GPU")
model = CnnClassifier(cfg)
model.build()
model.compile()
t = Trainer(cfg, model, Loader(cfg, rng))
t0 = time.time()
acc, loss = t.run(force_save=True)
dt = time.time() - t0
peak = tf.config.experimental.get_memory_info("GPU:0")["peak"] if gpus else 0
saved = t.saved_model_path
reloaded = tf.keras.models.load_model(saved)
x, y = make(64, np.random.default_rng(1))
probs = reloaded.predict(x, verbose=0)
pacc = float((probs.argmax(1) == y).mean())
print(
    json.dumps(
        {
            "gpus": len(gpus),
            "train_s": round(dt, 1),
            "test_acc": round(float(acc), 3),
            "predict_acc": round(pacc, 3),
            "gpu_peak_mib": round(peak / 2**20),
            "saved": Path(saved).name if saved else None,
            "probs_sum_ok": bool(np.allclose(probs.sum(1), 1, atol=1e-3)),
        }
    )
)
