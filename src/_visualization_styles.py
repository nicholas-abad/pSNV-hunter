from dash import html

PLOTLY_BOLDED_STYLE = {
    "fontSize": "18px",     # Match Plotly's default title size
    "color": "#2b3f5e",         # Match Plotly's default title color
    "fontWeight": "bold",   # Ensure bold styling
    "textAlign": "center"   # Center the title horizontally
}

# Colours used when rendering a sequence context base by base.
NUCLEOTIDE_COLORS = {
    "C": "#255c99",
    "T": "#d62839",
    "G": "#f7b32b",
    "A": "#58b67f",
    ",": "#000000",
}

# Fallback for anything that is not one of the four bases -- 'N', lowercase
# bases and IUPAC ambiguity codes all appear in real sequence contexts, and
# looking them up directly used to raise KeyError mid-render.
UNKNOWN_BASE_COLOR = "#6c757d"

SEPARATION_LINE_FOR_TABS = html.Hr(
    style={
        "borderTop": "2px solid #bbb",  # Subtle gray line
        "width": "80%",                 # Make the line shorter than full width
        "margin": "20px auto"           # Add spacing and center the line
    }
)
