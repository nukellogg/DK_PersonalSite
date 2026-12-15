FROM nginx:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY index.html /usr/share/nginx/html/index.html
COPY images/ /usr/share/nginx/html/images/
COPY data/ /usr/share/nginx/html/data/
COPY gallery/ /usr/share/nginx/html/gallery/
COPY worldcup/ /usr/share/nginx/html/worldcup/
