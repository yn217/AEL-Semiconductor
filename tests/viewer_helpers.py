def enable_follow(page):
    button = page.locator("#follow")
    if button.get_attribute("aria-pressed") != "true":
        button.click()


def show_candidate(page):
    button = page.locator("#candidate-preview")
    if button.is_visible() and button.get_attribute("aria-pressed") != "true":
        button.click()
