from __future__ import annotations


class OutputServices:
    """What an output needs from the viewer: the settings, the registry of loaded outputs and the temporal state.

    Outputs are created in many places (drag and drop, project load, `from_json`) with format specific
    constructors, so the services are bound to `OutputServicesUser` by the viewer rather than passed in.
    """

    def __init__(self, settings, registry, temporal, output_renamed=lambda output: None,
                 reference_time_changed=lambda output, old_reference_time: None):
        self.settings = settings
        self.registry = registry
        self.temporal = temporal
        self.output_renamed = output_renamed
        self.reference_time_changed = reference_time_changed

    def outputs(self, name: str = '') -> list:
        return self.registry.outputs(name)

    def map_layer_to_output(self, layer):
        return self.registry.map_layer_to_output(layer)

    def configure_temporal_controller(self):
        self.temporal.configure(self.registry.outputs_by_id)


class OutputServicesUser:
    """Base for output classes (and their helpers) that need `OutputServices`. `services` is None until a viewer binds it."""

    services: OutputServices | None = None

    @staticmethod
    def bind_services(services: OutputServices | None):
        OutputServicesUser.services = services
