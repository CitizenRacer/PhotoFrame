"""Build the Cloudflare mTLS client with the shared panel driver."""
import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import esp32

Frame = cg.esphome_ns.namespace("photoframe").class_("Frame", cg.Component)
CONFIG_SCHEMA = cv.Schema({cv.GenerateID(): cv.declare_id(Frame)}).extend(cv.COMPONENT_SCHEMA)


async def to_code(config):
    for component in ("json", "esp_http_client", "esp_driver_spi", "esp_https_ota"):
        esp32.include_builtin_idf_component(component)
    esp32.require_full_certificate_bundle()
    # Reuse the hardware driver and Seattle scheduling code from the IDF build.
    from pathlib import Path
    shared = Path(__file__).resolve().parents[3] / "firmware/main"
    for name in ("panel.c", "rotation.h", "cache.h"):
        esp32.add_extra_build_file("src/" + name, shared / name)
    esp32.add_extra_build_file("src/receiver.h", shared.parents[1] / "receiver.h")
    await cg.register_component(cg.new_Pvariable(config["id"]), config)
