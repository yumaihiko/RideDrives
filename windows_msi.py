"""Package the expanded PyInstaller runtime to avoid unpacking it on every launch."""

import uuid
import xml.etree.ElementTree as ET
from pathlib import Path


def manifest():
    root = ET.Element("Wix", xmlns="http://wixtoolset.org/schemas/v4/wxs")
    fragment = ET.SubElement(root, "Fragment")
    base = Path("dist/RideDrive")
    parent = ET.SubElement(fragment, "DirectoryRef", Id="INSTALLDIR")
    group = ET.SubElement(fragment, "ComponentGroup", Id="Runtime")

    def visit(directory, node):
        relative = directory.relative_to(base).as_posix()
        key = uuid.uuid5(
            uuid.NAMESPACE_URL, "https://github.com/yumaihiko/RideDrives/" + relative
        )
        ident = "D" + key.hex
        sub = ET.SubElement(node, "Directory", Id=ident, Name=directory.name)
        comp = ET.SubElement(
            group, "Component", Id="C" + ident, Directory=ident, Guid=str(key).upper()
        )
        ET.SubElement(
            comp,
            "RegistryValue",
            Root="HKCU",
            Key=r"Software\RideDrive\Setup",
            Name=ident,
            Type="integer",
            Value="1",
            KeyPath="yes",
        )
        ET.SubElement(comp, "RemoveFolder", Id="R" + ident, On="uninstall")
        for path in sorted(directory.iterdir()):
            if path.is_dir():
                visit(path, sub)
            else:
                ET.SubElement(
                    comp,
                    "File",
                    Id="F" + uuid.uuid5(key, path.name).hex,
                    Source=str(path),
                )

    visit(base / "_internal", parent)
    ET.ElementTree(root).write("build/runtime.wxs", encoding="utf-8")
