"""Generate one shared opt-in diagnostics code and its server-side hash."""

import hashlib
import secrets

COLORS = (
    "Amber", "Azure", "Beige", "Black", "Bronze", "Cobalt", "Copper", "Coral",
    "Cream", "Cyan", "Denim", "Gold", "Indigo", "Ivory", "Jade", "Khaki",
    "Lilac", "Lime", "Maroon", "Mauve", "Navy", "Ochre", "Olive", "Onyx",
    "Peach", "Pearl", "Plum", "Ruby", "Silver", "Teal", "Umber", "Violet",
)
ANIMALS = (
    "Badger", "Beaver", "Bison", "Bobcat", "Cougar", "Coyote", "Dingo", "Eagle",
    "Falcon", "Ferret", "Finch", "Fox", "Gecko", "Gopher", "Heron", "Jaguar",
    "Koala", "Lemur", "Lizard", "Lynx", "Mantis", "Moose", "Otter", "Osprey",
    "Panda", "Parrot", "Puma", "Rabbit", "Raven", "Tiger", "Turtle", "Walrus",
)


def main() -> None:
    code = "-".join(f"{secrets.choice(COLORS)}{secrets.choice(ANIMALS)}" for _ in range(8))
    digest = hashlib.sha256(code.encode("ascii")).hexdigest()
    print(f"Share this strong diagnostics code with consenting participants: {code}")
    print(f"Add this SHA-256 hash to the Modal invite secret: {digest}")


if __name__ == "__main__":
    main()
