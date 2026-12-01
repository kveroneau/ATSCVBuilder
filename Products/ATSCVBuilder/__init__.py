from .cv import (
    CV,
    ExperienceEntry,
    TailoredCV,
    manage_addCV,
    manage_addCVForm,
    manage_addExperienceEntry,
    manage_addExperienceEntryForm,
    manage_addTailoredCV,
    manage_addTailoredCVForm,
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
    context.registerClass(
        TailoredCV,
        constructors=(
            manage_addTailoredCVForm,
            manage_addTailoredCV,
        ),
        icon=None,
    )
