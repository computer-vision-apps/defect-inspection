"""Pinned dataset sources. Hashes were recorded the first time each file was downloaded and checked."""
from dataclasses import dataclass

DATA_ROOT = ".local/data"
SPLIT_SEED = 6061
VALIDATION_SHARE = 0.30


@dataclass(frozen=True)
class VisaSource:
    url: str = "https://amazon-visual-anomaly.s3.us-west-2.amazonaws.com/VisA_20220922.tar"
    size: int = 1_929_840_640
    sha256: str = "2eb8690c803ab37de0324772964100169ec8ba1fa3f7e94291c9ca673f40f362"
    license: str = "CC BY 4.0"
    categories: tuple[str, ...] = ("pcb1", "capsules")


@dataclass(frozen=True)
class MvtecMirror:
    """Third-party Hugging Face copy of MVTec AD. The official download sits behind a registration form."""
    repo: str = "Voxel51/mvtec-ad"
    revision: str = "30a183a3b96e3aef953f230784b123b719b09d97"
    samples_sha256: str = "dbbbb94cee2ddec28c1eef318733d07df4d59b9cc066e62e6aeef386c1db281d"
    license_sha256: str = "a355a57937552790ebd751f8a8026b23882160ab73f1c38f8030456dfcf1a330"
    license: str = "CC BY-NC-SA 4.0"
    categories: tuple[str, ...] = ("bottle", "screw", "metal_nut", "carpet")

    @property
    def resolve(self) -> str:
        return f"https://huggingface.co/datasets/{self.repo}/resolve/{self.revision}/"

    @property
    def tree(self) -> str:
        return f"https://huggingface.co/api/datasets/{self.repo}/revision/{self.revision}?blobs=true"


VISA = VisaSource()
MVTEC = MvtecMirror()

# Defect class names for the VisA masks, from amazon-science/spot-diff utils/id2class.py (Apache-2.0).
VISA_CLASSES: dict[str, dict[int, str]] = {
    "pcb1": {1: "Bent", 2: "Melt", 3: "Scratch", 4: "Missing"},
    "capsules": {1: "Bubble", 2: "Discolor", 3: "Scratch", 4: "Leak", 5: "Misshape"},
}
