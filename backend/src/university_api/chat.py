"""Interactive local questions with bounded, per-session clarification context."""

from university_api.answering import Conversation


def main():
    """Display real backend results and referrals without saving questions."""
    print("University Handbook Assistant - local preview v4")
    print("Ask in English. Short grade/programme follow-ups are supported.")
    print("/exit quits; /new clears context; /sources shows the last exact evidence.")
    print("Answers use the supplied handbook v5.10122025; current policies are unverified.")
    print("The first semantic search may take a few seconds to load the local model.")
    session = Conversation()
    last = None
    while True:
        try:
            question = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            return
        if question.lower() in {"/exit", "/quit"}:
            return
        if question.lower() == "/new":
            session = Conversation()
            last = None
            print("Started a new local conversation.")
            continue
        if question.lower() == "/sources":
            if not last or not last["sources"]:
                print("No supporting quotation for the last response.")
            else:
                for source in last["sources"]:
                    print(f"\nPDF page {source['pdf_page']}: {source['quote']}")
            continue
        if not question:
            continue
        try:
            last = session.ask(question)
        except ValueError as error:
            print(str(error))
            continue
        except (RuntimeError, OSError):
            print(
                "The local knowledge/model resources could not be loaded. Please report this error; no answer was generated."
            )
            continue
        print(f"\n[{last['status']}] {last['answer']}")
        if last.get("next_step") and last["status"] != "answer":
            print(f"Next step: {last['next_step']}")
        pages = sorted({s["pdf_page"] for s in last["sources"]})
        if pages:
            filename = last["sources"][0]["filename"]
            label = "page" if len(pages) == 1 else "pages"
            print(f"Source: {filename} - PDF {label} {', '.join(map(str, pages))}")


if __name__ == "__main__":
    main()
