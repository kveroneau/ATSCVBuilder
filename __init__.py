from .cv import CV, ExperienceEntry, manage_addCV, manage_addExperienceEntry


def initialize(context):
    context.registerClass(
        CV,
        constructors=(
            cv_add_form_wrapper,
            manage_addCV,
        ),
        icon=None,
    )
    context.registerClass(
        ExperienceEntry,
        constructors=(
            entry_add_form_wrapper,
            manage_addExperienceEntry,
        ),
        icon=None,
    )


def cv_add_form_wrapper(self, REQUEST=None):
    return self.manage_addCVForm(self, REQUEST)


def entry_add_form_wrapper(self, REQUEST=None):
    return self.manage_addExperienceEntryForm(self, REQUEST)
