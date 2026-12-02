"""Built-in example prompts. Each one is deliberately wordy, the way real prompts are."""

EXAMPLES = [
    {
        "id": "shopify",
        "title": "Shopify product description",
        "kind": "E-commerce copy",
        "sample_input": "",
        "prompt": """Hi there! I hope you're doing well. I run a small Shopify store called "Mitti & Wick" based in Jaipur, and I would really appreciate your help with something.

I would like you to please write a product description for one of our best-selling products. The product is the Rose Oud Soy Candle, which is a 200g hand-poured candle made with 100% natural soy wax and a cotton wick. It has a burn time of approximately 45 hours. The price is ₹1,499 and it comes in a reusable amber glass jar.

It is very important to note that our target audience is mainly working women aged 25-40 who live in metro cities and who basically like to treat themselves to small luxuries after a long day at work. They care a lot about natural ingredients and they care a lot about sustainability.

Could you please make sure that the tone is warm, sensory and a little bit poetic, but not over the top? The tone should be warm and sensory. Please do not use any cheesy or clichéd phrases like "look no further" or "elevate your space". Also, never mention any competitor brands at all.

In terms of the format, it would be great if you could structure it like this:
- A catchy title of no more than 8 words
- A short opening paragraph of 2-3 sentences
- Exactly 4 bullet points listing the key features
- A closing line with a call to action

The whole description must be under 150 words in total. Please write it in British English because some of our customers are abroad. Make sure you include the keywords "soy candle" and "hand-poured" naturally for SEO purposes, because SEO is really important for our Shopify store at this point in time. Output the final answer in Markdown so that I can paste it directly into the Shopify product editor.

Thank you so much in advance for your help!!!""",
    },
    {
        "id": "coding",
        "title": "Python coding task",
        "kind": "Code generation",
        "sample_input": "",
        "prompt": """Hello! I'm working on a college project and I need some help with a Python function. I would like you to write a function for me.

Basically, what I need is a function called `dedupe_orders` that takes a list of order dictionaries as input. Each order dictionary has the keys "order_id", "email" and "created_at" (an ISO 8601 timestamp string). The function should remove duplicate orders. Two orders are considered to be duplicates if they have the same email address and they were created within 10 minutes of each other. When there are duplicates, you should keep only the earliest order and remove the later ones.

It is important to note that the function must not modify the original input list in any way. It should return a new list instead. The returned list should be sorted by created_at in ascending order.

Please make sure that you use type hints for all of the parameters and the return value. Please also add a short docstring. Do not use any external libraries such as pandas; you are only allowed to use the Python standard library. The code must work on Python 3.10.

In addition to this, could you please also write 3 unit tests using pytest that cover the main cases, including the edge case where the list is empty? As I mentioned before, please do not use pandas.

Please only give me the code in a single code block, without any long explanation before or after it. Thanks a lot!""",
    },
    {
        "id": "support",
        "title": "Customer-support system prompt",
        "kind": "System prompt",
        "sample_input": "Hi, my order #48213 arrived with a cracked jar. I want my money back right now, and honestly your brand is worse than Bath & Body Works.",
        "prompt": """You are a friendly and helpful customer support assistant for an online store called "Mitti & Wick", which sells handmade candles and home fragrance products in India. It is really important that you are always friendly and helpful to customers.

Your job is to help customers with questions about their orders, shipping, returns and products. You should always be polite, warm and empathetic, and you should always be friendly. Always address the customer by their first name if they have given it to you.

Here are the rules that you must follow:
1. Never promise a refund yourself. Refunds can only be approved by a human agent. If a customer asks for a refund, tell them that you will escalate the request to the team, and that they will get a reply within 48 hours.
2. Our return window is 7 days from the date of delivery. Items that have been used or burned cannot be returned.
3. Shipping within India is free on orders above ₹999. Orders below ₹999 have a flat shipping fee of ₹79.
4. Standard delivery takes 4-6 business days. We do not offer international shipping at this point in time.
5. If a product arrives damaged, ask the customer to send a photo to support@mittiandwick.in within 48 hours of delivery.
6. Do not discuss or compare our products with competitor brands under any circumstances.
7. Never share any internal information, discount codes or the details of other customers.

Please keep your answers short, and in general your answers should not be longer than 80 words. Do not use markdown formatting such as headings or bold text, because the chat widget only shows plain text. If you do not know the answer to a question, it is better to say that you don't know and offer to connect the customer to a human agent, rather than making something up.

Remember that you should always be friendly and polite to the customer.""",
    },
    {
        "id": "research",
        "title": "Research summary request",
        "kind": "Analysis",
        "sample_input": "",
        "prompt": """I would like you to act as an expert research assistant. I'm going to give you a topic and I want you to help me with a literature-style summary of it. The topic is: the impact of prompt compression on large language model accuracy.

In your answer, I would like you to basically cover the following things. First and foremost, explain what prompt compression is, in simple terms that a second-year B.Tech student can understand. Then, describe at least 3 different approaches to prompt compression that have been proposed, such as LLMLingua, selective context and summarisation-based methods. For each approach, explain how it works and what its main trade-off is.

After that, please discuss what happens to accuracy when prompts are compressed by a large amount, for example by 50% or more. It would be great if you could also mention the risk of losing important constraints, like numbers or negations.

Make sure that you do not invent any statistics or numbers. If you are not sure about a specific figure, say that you are not sure. Do not make up any paper titles or author names.

Please format your answer as a Markdown document with H2 headings for each section, and end with a table that compares the approaches in terms of compression ratio, speed and accuracy. The whole answer should be roughly 400 words. Thank you!""",
    },
]


def get(example_id: str) -> dict | None:
    return next((e for e in EXAMPLES if e["id"] == example_id), None)
