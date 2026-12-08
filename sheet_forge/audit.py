"""Bounded local residual text check; no original text is exposed in reports."""
class TextAudit:
    def __init__(self, normalized):
        self.exact=set(normalized)
        self.partial={}
        # Whole normalized source strings of 6..128 code points, not arbitrary fragments.
        for value in self.exact:
            if 6<=len(value)<=128:
                self.partial.setdefault(len(value),set()).add(value)

    def matches(self, value):
        if value in self.exact:
            return True
        for length,words in self.partial.items():
            if length>=len(value): continue
            if any(value[i:i+length] in words for i in range(len(value)-length+1)):
                return True
        return False
