from .cv import (
    CV,
    ExperienceEntry,
    manage_addCV,
    manage_addCVForm,
    manage_addExperienceEntry,
    manage_addExperienceEntryForm,
)

def initialize(context):
    context.registerClass(
        CV,
        constructors=(
            manage_addCVForm,
            manage_addCV,
        ),
        icon=None,
    )
    context.registerClass(
        ExperienceEntry,
        constructors=(
            manage_addExperienceEntryForm,
            manage_addExperienceEntry,
        ),
        icon=None,
    )
