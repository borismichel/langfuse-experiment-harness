"""Create the example dataset in Langfuse. Safe to run again: item ids are fixed."""

from langfuse import get_client

from experiment import DATASET_NAME

ITEMS = [
    ("I was charged twice for my subscription this month, please refund one of them.", "refund", "refund worded as a charge"),
    ("I want my money back, the product is not what I ordered.", "refund", "plain refund"),
    ("Can you send me the invoice for March?", "billing", "plain billing"),
    ("Why did my bill go up by 5 euros?", "billing", "plain billing"),
    ("I cannot log in, it says my password is wrong.", "account", "login problem is an account matter"),
    ("Please change the email address on my account.", "account", "plain account"),
    ("The app shows an error and crashes when I open the settings page.", "technical", "plain technical"),
    ("Please reimburse the payment for the cancelled order.", "refund", "refund worded as a payment"),
    ("The export has been slow since the last update.", "technical", "no error keyword"),
    ("My card was declined but I still see a pending amount.", "billing", "billing without a billing keyword"),
]


def main() -> None:
    langfuse = get_client()
    langfuse.create_dataset(
        name=DATASET_NAME,
        description="Support tickets with the category each should be routed to.",
        metadata={"owner": "experiment-harness demo"},
    )
    for number, (ticket, category, case) in enumerate(ITEMS, start=1):
        langfuse.create_dataset_item(
            id=f"ticket-routing-{number:02d}",
            dataset_name=DATASET_NAME,
            input={"ticket": ticket},
            expected_output={"category": category},
            metadata={"case": case},
        )
    langfuse.flush()
    print(f"Seeded {len(ITEMS)} items into dataset '{DATASET_NAME}'.")


if __name__ == "__main__":
    main()
