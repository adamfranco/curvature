# -*- coding: UTF-8 -*-
import sys

class Validate(object):
    @classmethod
    def parse(cls, argv):
        return cls()

    def process(self, iterable):
        for collection in iterable:
            errors = self.find_errors(collection)
            if errors:
                self.report(collection, errors)
            yield collection

    def find_errors(self, collection):
        """Answer a list of messages describing where the ways in a collection
        don't join up end to end."""
        errors = []
        previous = None
        total = len(collection['ways'])
        try:
            for i, way in enumerate(collection['ways'], start=1):
                if previous is not None:
                    # check that the first ref is the same as the last of the previous
                    if way['refs'][0] != previous['refs'][-1]:
                        errors.append('{} of {}. Way {} first refs {} != previous way {} last refs {}'.format(i, total, way['id'], way['refs'][0], previous['id'], previous['refs'][-1]))

                    # check that the first coord is the same as the last of the previous
                    if way['coords'][0] != previous['coords'][-1]:
                        errors.append('{} of {}. Way {} first coord {} != previous way {} last coord {}'.format(i, total, way['id'], way['coords'][0], previous['id'], previous['coords'][-1]))

                    # check that the start of our first segment matches the end of the last way's last segment.
                    if 'segments' in way and way['segments'][0]['start'] != previous['segments'][-1]['end']:
                        errors.append('{} of {}. Way {} first segment start {} != previous way {} last segment end {}'.format(i, total, way['id'], way['segments'][0]['start'], previous['id'], previous['segments'][-1]['end']))

                previous = way
        except (KeyError, IndexError, TypeError) as e:
            errors.append('Exception: {!r}'.format(e))
        return errors

    def report(self, collection, errors):
        total = len(collection['ways'])
        for i, way in enumerate(collection['ways'], start=1):
            try:
                sys.stderr.write("{} of {}, id: {}, first_ref: {}, last_ref: {}\n".format(i, total, way['id'], way['refs'][0], way['refs'][-1]))
            except (KeyError, IndexError, TypeError):
                sys.stderr.write("{} of {}, id: {}\n".format(i, total, way.get('id')))
        sys.stderr.write("\n")
        for error in errors:
            sys.stderr.write("Error: {}\n".format(error))
