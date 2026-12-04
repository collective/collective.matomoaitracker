from collective.matomoaitracker.bots import AGENT
from collective.matomoaitracker.bots import SEARCH
from collective.matomoaitracker.bots import TRAINING
from collective.matomoaitracker.bots import USER
from plone import api

import logging


logger = logging.getLogger(__name__)

CATEGORIES_RECORD = "matomoaitracker.matomo_bot_site_categories"


def add_agent_category(context):
    """Track the new category of AI agents where all categories are tracked.

    A site that chose some categories keeps its choice.
    """
    categories = api.portal.get_registry_record(CATEGORIES_RECORD, default=None)
    if categories is None or AGENT in categories:
        return
    if {USER, SEARCH, TRAINING} <= set(categories):
        api.portal.set_registry_record(CATEGORIES_RECORD, [*categories, AGENT])
        logger.info("AI agents are tracked in the AI bots site")
