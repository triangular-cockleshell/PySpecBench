"""Source positions for TOML string leaves, independent of secret matching.

tomllib validates/decodes the document. This lexical pass tracks table, dotted-key,
inline-table and array paths without searching for repeated leaf names.
"""
import tomllib


def string_locations(source):
    positions = {}
    array_tables = {}
    size = len(source)

    def space(index):
        while index < size:
            if source[index].isspace():
                index += 1
            elif source[index] == '#':
                end = source.find('\n', index)
                index = size if end < 0 else end + 1
            else:
                break
        return index

    def quoted(index):
        quote = source[index]
        multiline = source.startswith(quote * 3, index)
        cursor = index + (3 if multiline else 1)
        while cursor < size:
            if quote == '"' and source[cursor] == '\\':
                cursor += 2
                continue
            if source[cursor] == quote:
                if not multiline:
                    return cursor + 1
                end = cursor
                while end < size and source[end] == quote:
                    end += 1
                if end - cursor >= 3:
                    return end
                cursor = end
            else:
                cursor += 1
        raise AssertionError('Validated TOML has an unterminated lexical string')

    def keys(index):
        result = []
        while True:
            while index < size and source[index] in ' \t':
                index += 1
            if source[index] in "\"'":
                end = quoted(index)
                result.append(tomllib.loads('key=' + source[index:end])['key'])
                index = end
            else:
                end = index
                while end < size and (source[end].isascii() and (source[end].isalnum() or source[end] in '_-')):
                    end += 1
                assert end > index, 'Validated TOML key cannot be tokenized'
                result.append(source[index:end])
                index = end
            while index < size and source[index] in ' \t':
                index += 1
            if index >= size or source[index] != '.':
                return tuple(result), index
            index += 1

    def value(index, path):
        index = space(index)
        if source[index] in "\"'":
            assert path not in positions, 'Duplicate TOML string path'
            positions[path] = (source.count('\n', 0, index) + 1,
                               index - source.rfind('\n', 0, index))
            return quoted(index)
        if source[index] == '[':
            index = space(index + 1)
            item = 0
            while source[index] != ']':
                index = space(value(index, path + (item,)))
                item += 1
                if source[index] == ',':
                    index = space(index + 1)
                else:
                    assert source[index] == ']', 'Validated TOML array separator is missing'
            return index + 1
        if source[index] == '{':
            index = space(index + 1)
            while source[index] != '}':
                parts, index = keys(index)
                assert source[index] == '='
                index = space(value(index + 1, path + parts))
                if source[index] == ',':
                    index = space(index + 1)
                else:
                    assert source[index] == '}', 'Validated TOML inline-table separator is missing'
            return index + 1
        # A non-string scalar may contain a space between its date and time.
        # Its value is supplied by tomllib, so only delimiters matter here.
        while index < size and source[index] not in ',]}#\r\n':
            index += 1
        return index

    def header_path(parts, is_array):
        path = ()
        for index, part in enumerate(parts):
            path += (part,)
            if path in array_tables and (not is_array or index < len(parts) - 1):
                path += (array_tables[path] - 1,)
        if is_array:
            count = array_tables.get(path, 0)
            array_tables[path] = count + 1
            path += (count,)
        return path

    index = 0
    table = ()
    while (index := space(index)) < size:
        if source[index] == '[':
            is_array = source.startswith('[[', index)
            parts, index = keys(index + (2 if is_array else 1))
            closing = ']]' if is_array else ']'
            assert source.startswith(closing, index), 'Validated TOML header cannot be tokenized'
            table = header_path(parts, is_array)
            index += len(closing)
        else:
            parts, index = keys(index)
            assert source[index] == '='
            index = value(index + 1, table + parts)
    return positions
