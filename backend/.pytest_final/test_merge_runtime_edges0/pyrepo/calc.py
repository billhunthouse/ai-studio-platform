def add(a, b):
    return a + b


def apply(op, a, b):
    table = {"add": add}
    return table[op](a, b)
