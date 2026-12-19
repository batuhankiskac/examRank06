#include <string.h>
#include <unistd.h>
#include <stdlib.h>
#include <stdio.h>
#include <sys/socket.h>
#include <sys/select.h>
#include <netinet/in.h>

int		sockfd, max_fd, next_id = 0;
int		ids[65536];
char	*bufs[65536];
fd_set	all_fds, read_fds, write_fds;
char	send_buf[64], recv_buf[4097];

// Given in the exam's main.c, unchanged.
int extract_message(char **buf, char **msg)
{
	char	*newbuf;
	int	i;

	*msg = 0;
	if (*buf == 0)
		return (0);
	i = 0;
	while ((*buf)[i])
	{
		if ((*buf)[i] == '\n')
		{
			newbuf = calloc(1, sizeof(*newbuf) * (strlen(*buf + i + 1) + 1));
			if (newbuf == 0)
				return (-1);
			strcpy(newbuf, *buf + i + 1);
			*msg = *buf;
			(*msg)[i + 1] = 0;
			*buf = newbuf;
			return (1);
		}
		i++;
	}
	return (0);
}

// Given in the exam's main.c, unchanged.
char *str_join(char *buf, char *add)
{
	char	*newbuf;
	int		len;

	if (buf == 0)
		len = 0;
	else
		len = strlen(buf);
	newbuf = malloc(sizeof(*newbuf) * (len + strlen(add) + 1));
	if (newbuf == 0)
		return (0);
	newbuf[0] = 0;
	if (buf != 0)
		strcat(newbuf, buf);
	free(buf);
	strcat(newbuf, add);
	return (newbuf);
}

void	fatal(void)
{
	write(2, "Fatal error\n", 12);
	exit(1);
}

// Only fds select() reported writable: a lazy client is skipped, never blocked on.
// MSG_NOSIGNAL: a peer that already closed makes send() fail with EPIPE instead of
// killing the server with SIGPIPE (seen on Linux when many clients close at once).
void	broadcast(int except, char *msg)
{
	for (int fd = 0; fd <= max_fd; fd++)
		if (FD_ISSET(fd, &write_fds) && fd != except && fd != sockfd)
			send(fd, msg, strlen(msg), MSG_NOSIGNAL);
}

int	main(int ac, char **av)
{
	if (ac != 2)
	{
		write(2, "Wrong number of arguments\n", 26);
		exit(1);
	}
	sockfd = socket(AF_INET, SOCK_STREAM, 0);
	if (sockfd < 0)
		fatal();

	struct sockaddr_in	addr;
	bzero(&addr, sizeof(addr));
	addr.sin_family = AF_INET;
	addr.sin_addr.s_addr = htonl(2130706433); // 127.0.0.1
	addr.sin_port = htons(atoi(av[1]));
	if (bind(sockfd, (const struct sockaddr *)&addr, sizeof(addr)) != 0)
		fatal();
	if (listen(sockfd, 128) != 0)
		fatal();

	FD_ZERO(&all_fds);
	FD_SET(sockfd, &all_fds);
	max_fd = sockfd;

	while (1)
	{
		read_fds = write_fds = all_fds;
		if (select(max_fd + 1, &read_fds, &write_fds, 0, 0) < 0)
			continue;
		for (int fd = 0; fd <= max_fd; fd++)
		{
			if (!FD_ISSET(fd, &read_fds))
				continue;
			if (fd == sockfd)
			{
				int client = accept(sockfd, 0, 0);
				if (client < 0)
					continue;
				if (client > max_fd)
					max_fd = client;
				ids[client] = next_id++;
				bufs[client] = 0;
				FD_SET(client, &all_fds);
				sprintf(send_buf, "server: client %d just arrived\n", ids[client]);
				broadcast(client, send_buf);
				continue;
			}
			int n = recv(fd, recv_buf, 4096, 0);
			if (n <= 0)
			{
				sprintf(send_buf, "server: client %d just left\n", ids[fd]);
				broadcast(fd, send_buf);
				free(bufs[fd]);
				bufs[fd] = 0;
				FD_CLR(fd, &all_fds);
				FD_CLR(fd, &write_fds); // closed fd must not get later broadcasts this round
				close(fd);
				continue;
			}
			recv_buf[n] = 0;
			bufs[fd] = str_join(bufs[fd], recv_buf);
			if (bufs[fd] == 0)
				fatal();
			char	*msg;
			int		ret;
			while ((ret = extract_message(&bufs[fd], &msg)) == 1)
			{
				sprintf(send_buf, "client %d: ", ids[fd]);
				broadcast(fd, send_buf);
				broadcast(fd, msg);
				free(msg);
			}
			if (ret < 0)
				fatal();
		}
	}
	return (0);
}
