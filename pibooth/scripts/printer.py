# -*- coding: utf-8 -*-

"""Script to display the configuration of the printer.
"""

import sys
import json
import cups
from pibooth.utils import LOGGER, configure_logging
from pibooth.config import PiConfigParser
from pibooth.plugins import create_plugin_manager
from pibooth.printer import resolve_cups_queue


def main():
    """Application entry point.
    """
    configure_logging()
    plugin_manager = create_plugin_manager()
    config = PiConfigParser("~/.config/pibooth/pibooth.cfg", plugin_manager)

    conn = cups.Connection()
    configured = config.get('PRINTER', 'printer_name')
    name, printers = resolve_cups_queue(conn, configured)

    if not name:
        if not configured or configured.lower() == 'default':
            LOGGER.warning("No printer configured in CUPS (see http://localhost:631)")
        elif printers:
            LOGGER.warning(
                "No printer named '%s' in CUPS. Available queues: %s",
                configured, ', '.join(sorted(printers)))
        else:
            LOGGER.warning("No printer named '%s' in CUPS (no queues found)", configured)
        return

    LOGGER.info("Resolved printer queue '%s' (printer_name in config: %r)", name, configured)

    f = conn.getPPD(name)
    ppd = cups.PPD(f)
    groups = ppd.optionGroups
    options = []
    for group in groups:
        group_name = "{} - {}".format(group.name, group.text)
        for opt in group.options:
            option = {'group': group_name}
            values = list(map(lambda x: x["choice"], opt.choices))
            texts = list(map(lambda x: x["text"], opt.choices))
            option['keyword'] = opt.keyword
            option['value'] = opt.defchoice
            option['description'] = opt.text
            if values != texts:
                option['choices'] = dict([(v, texts[values.index(v)]) for v in values])
            else:
                option['choices'] = values
            options.append(option)

    if '--json' in sys.argv:
        print(json.dumps(dict([(option['keyword'], option['value']) for option in options])))
    else:
        for option in options:
            print("{} = {}".format(option['keyword'], option['value']))
            print("     Description: {}".format(option['description']))
            if isinstance(option['choices'], dict):
                choices = ["{} = {}".format(value, descr) for value, descr in option['choices'].items()]
                print("     Choices:     {}".format(choices[0]))
                for choice in choices[1:]:
                    print("                  {}".format(choice))
            else:
                print("     Choices:     {}".format(", ".join(option['choices'])))

            print()


if __name__ == "__main__":
    main()
